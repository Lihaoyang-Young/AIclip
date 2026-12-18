"""Observe each source without a target, then align immutable complete events."""
import json
import math
import os
from pathlib import Path
import re
import uuid
from dataclasses import asdict
from urllib.parse import urlsplit

from pydantic import Field, StrictBool, StrictInt, model_validator
from typing import Literal
from core.analyzer import analyze, call_model
from core.pipeline import probe_uploads
from core.schemas import Upload, Workflow
from server.shooting import digest
from server.shooting_models import StrictModel
from server.services import ServiceError, _json_dumps, _json_loads, _now_text

from server.speech_timing import aligned_range, interval_risks, model_path, recognize

from server.speech_chunks import pause_chunks, supported_span

PARAFORMER = os.getenv('DU10_PARAFORMER_MODEL', '').strip()
PIPELINE = 'complete-events-v19.3-' + digest([model_path(), PARAFORMER])[:12]


class ActionPhase(StrictModel):
    kind: Literal['preparation','action','result']
    start_us: StrictInt = Field(ge=0)
    end_us: StrictInt = Field(gt=0)
    evidence: str = Field(min_length=1,max_length=2000)


class ObservedEvent(StrictModel):
    event_id: str = Field(min_length=1,max_length=80)
    kind: Literal['action','speech','scene']
    start_us: StrictInt = Field(ge=0)
    end_us: StrictInt = Field(gt=0)
    description: str = Field(min_length=1,max_length=4000)
    evidence: str = Field(min_length=1,max_length=4000)
    confidence: Literal['supported','uncertain']
    complete: StrictBool
    requires: list[str] = Field(default_factory=list,max_length=40)
    phases: list[ActionPhase] = Field(default_factory=list,max_length=3)

    @model_validator(mode='after')
    def interval(self):
        if self.start_us >= self.end_us:
            raise ValueError('观察事件区间无效')
        previous=self.start_us
        kinds=[]
        for phase in self.phases:
            if not previous <= phase.start_us < phase.end_us <= self.end_us:
                raise ValueError('动作阶段必须位于同一事件内且按时间排列')
            previous=phase.end_us
            kinds.append(phase.kind)
        order = ['preparation', 'action', 'result']
        # A partial observation can begin mid-action. Never infer a missing phase.
        fragment = self.kind == 'action' and not self.complete and self.confidence == 'uncertain'
        expected = [k for k in order if k in kinds] if fragment else order[:len(kinds)]
        if kinds != expected:
            raise ValueError('动作阶段必须依次为准备、关键动作、结果')
        return self

    def full_action(self):
        return (len(self.phases)==3 and self.phases[0].start_us==self.start_us
                and self.phases[-1].end_us==self.end_us)


class Observations(StrictModel):
    events: list[ObservedEvent] = Field(max_length=40)

    @model_validator(mode='after')
    def references(self):
        events = {e.event_id:e for e in self.events}
        if len(events) != len(self.events):
            raise ValueError('观察事件ID重复')
        for e in self.events:
            if len(set(e.requires)) != len(e.requires) or any(dep not in events or events[dep].end_us > e.start_us for dep in e.requires):
                raise ValueError('语句或动作依赖必须指向先前完整事件')
        return self


def campus_observations(data):
    """Separate simultaneous visual context from earlier required actions."""
    class RawCampus(StrictModel):
        events: list[ObservedEvent] = Field(max_length=40)

    raw = RawCampus.model_validate(data)
    by_id = {e.event_id: e for e in raw.events}
    context = {}
    for event in raw.events:
        if event.kind != 'action' or len(set(event.requires)) != len(event.requires):
            continue
        for ref in event.requires.copy():
            scene = by_id.get(ref)
            if (scene and scene.kind == 'scene' and scene.complete and
                    scene.confidence == 'supported' and not scene.requires and
                    not scene.phases and scene.start_us <= event.start_us and
                    event.end_us <= scene.end_us):
                context.setdefault(event.event_id, []).append(ref)
                event.requires.remove(ref)
    return Observations.model_validate(raw.model_dump()), context


class BasketballEvent(ObservedEvent):
    # What the video actually establishes, independent of what a shot needs.
    outcome: Literal['net_entry','net_exit','miss','other_action','unknown'] = 'unknown'
    ball_landed: StrictBool = False


class BasketballObservations(Observations):
    events: list[BasketballEvent] = Field(max_length=40)


class Alignment(StrictModel):
    event_id: str
    confidence: Literal['supported','uncertain']
    evidence: str = Field(min_length=1,max_length=4000)


class CampusAlignment(Alignment):
    continuous_scene: StrictBool = False


class Alignments(StrictModel):
    candidates: list[Alignment] = Field(max_length=3)


class CampusAlignments(Alignments):
    candidates: list[CampusAlignment] = Field(max_length=3)


class SpeechAlignment(Alignment):
    preceding_ids: list[str] = Field(default_factory=list, max_length=39)


class SpeechAlignments(Alignments):
    candidates: list[SpeechAlignment] = Field(max_length=3)


def campus_preroll(event, events):
    """Recover up to one sampling interval before visible movement."""
    start = event['start_us']
    if event['kind'] != 'action' or event['requires'] or start == 0:
        return start
    for prev in events.values():
        if (prev['kind'] == 'scene' and prev['end_us'] == start and
                prev['complete'] and prev['confidence'] == 'supported' and
                not prev['requires'] and not prev.get('phases')):
            lead = max(prev['start_us'], start - 1_000_000)
            if not any(other is not prev and other['start_us'] < start and
                       other['end_us'] > lead for other in events.values()):
                return lead
    return start


def campus_postroll(event, events):
    """Hold the result for up to half a second in a verified adjacent state."""
    end = event['end_us']
    if event['kind'] != 'action':
        return end
    for after in events.values():
        if (after['kind'] == 'scene' and after['start_us'] == end and
                after['complete'] and after['confidence'] == 'supported' and
                not after.get('phases') and set(after['requires']) <= {event['event_id']}):
            tail = min(after['end_us'], end + 500_000)
            if not any(other is not after and other['start_us'] < tail and
                       other['end_us'] > end for other in events.values()):
                return tail
    return end


def speech_prefix(events, choice):
    """Only accept consecutive whole utterances through the cited final event."""
    ids = choice.preceding_ids + [choice.event_id]
    ordered = sorted(events, key=lambda key: events[key]['start_us'])
    end = ordered.index(choice.event_id) + 1
    if len(ids) > end or ordered[end-len(ids):end] != ids:
        raise ValueError('口播语段必须连续且按原声顺序引用')
    for i, key in enumerate(ids):
        if events[key]['kind'] != 'speech':
            raise ValueError('口播语段不能夹入非语音事件')
        if i and not 0 <= events[key]['start_us'] - events[ids[i-1]]['end_us'] <= 3_000_000:
            raise ValueError('口播事件重叠或不连续')
    return set(ids)


def speech_onset_after_fragment(previous, first, pauses):
    """Estimate a shared boundary only when a trailing fragment runs unusually long."""
    start = first['start_us']
    if (previous['kind'] != 'speech' or previous['complete'] or
            previous['confidence'] != 'supported' or previous['end_us'] != start or
            previous['requires'] or first['requires']):
        return start
    left = len(re.findall(r'[一-鿿]', previous['evidence']))
    right = len(re.findall(r'[一-鿿]', first['evidence']))
    if min(left, right) < 10:
        return start
    lo = previous['start_us']
    hi = first['end_us']
    # Only consider mismatched speaking rates, never a complete preceding line.
    if (start-lo)*right < 1.5*(hi-start)*left:
        return start
    estimate = lo + (hi-lo)*left//(left+right)
    options = [b for a,b in pauses if lo < a < b < start and b-a >= 1_000_000
               and abs(b-estimate) <= (hi-lo)//8 and start-b <= (start-lo)//2]
    return min(options, key=lambda b:abs(b-estimate), default=start)


def refine_speech(events, choice, pauses, shot, trace):
    """Reconcile coarse transcript boundaries against the original recording."""
    speech_prefix(events, choice)
    keys = choice.preceding_ids + [choice.event_id]
    def usable(e):
        return e['kind']=='speech' and e['complete'] and e['confidence']=='supported'
    if not pauses or choice.confidence!='supported' or not all(usable(events[k]) for k in keys):
        return events, choice
    ordered = sorted(events, key=lambda k: events[k]['start_us'])
    following = ordered.index(keys[-1])+1
    purpose = shot.get('purpose','')
    # A short demonstrative verdict immediately after the reasoning belongs
    # with it when the shot explicitly requests a conclusion.
    if following < len(ordered) and re.search('结论|总结|收束|推论', purpose):
        k = ordered[following]
        tail = events[k]
        if (usable(tail) and set(tail['requires']) <= set(keys) and
                0 <= tail['start_us']-events[keys[-1]]['end_us'] <= 500_000 and
                tail['end_us']-tail['start_us'] <= 5_000_000 and
                re.fullmatch(r'(?:那+|所以|因此|由此|可见|这+).{0,15}(?:不可能|矛盾|成立|不成立|得证|正确|错误)(?:的|了)?[。！!]*',tail['evidence'])):
            choice = choice.model_copy(update=dict(event_id=k, preceding_ids=keys))
            keys = keys + [k]
    first, last = events[keys[0]], events[keys[-1]]
    start, end = first['start_us'], last['end_us']
    intro = re.match(r'^.{1,30}?(?:理解|解释|讲解|分析|来看|介绍).{0,12}?[，。](?=就是|也就是说|具体来说)', first['evidence'])
    anchor = start
    # A discourse marker alone cannot distinguish a preface from a
    # qualification or negation. Only suggest explicit introductory phrases.
    if (intro and not first['requires'] and not re.search('引入|过渡|开场|引导', purpose)
            and re.fullmatch(r'(?:我们|大家|下面|接下来)?(?:先|一起)?(?:来看|来介绍|来讲解)[，。]',intro.group())):
        estimate = start + (first['end_us']-start)*intro.end()//len(first['evidence'])
        near = [(a,b) for a,b in pauses if start < a < b < first['end_us']
                and abs((a+b)//2-estimate) <= 1_000_000]
        if near:
            anchor = min(near,key=lambda ab:abs(sum(ab)//2-estimate))[1]
    intro_split = anchor != start
    pos = ordered.index(keys[0])
    if pos and not intro_split:
        anchor = speech_onset_after_fragment(events[ordered[pos-1]], first, pauses)
    # Use the silence immediately before the estimated onset. Keep a short
    # breath before speech, and more room after a long break. Round outward.
    tick = 100_000
    leads = [(a,b) for a,b in pauses if a <= anchor and anchor-b <= 1_500_000]
    tails = [(a,b) for a,b in pauses if a <= end and end-b <= 500_000]
    lo, hi = start, end
    if leads:
        a,b = leads[-1]
        handle = 3*tick if b-a >= 1_000_000 else tick
        lo = max(a, (b-handle)//tick*tick)
    if tails:
        a,b = tails[-1]
        hi = min(b, (a+2*tick-1)//tick*tick)
    # Do not jump over speech when a nearby pause is absent or very long.
    if anchor == start and lo > start and not any(a <= start <= lo <= b for a,b in pauses):
        lo = start
    if abs(hi-end) > 1_500_000:
        hi = end
    if lo >= min(first['end_us'],hi) or hi <= last['start_us']:
        return events, choice
    # Quiet windows do not establish the location of words outside them.
    # Never auto-approve crossing a neighbouring utterance or removing voice.
    proposed = [lo, hi]
    review = []
    def quiet(left, right):
        return any(a <= left and right <= b for a,b in pauses)
    if lo > start and not quiet(start, lo):
        review.append('起点调整会删去疑似语音')
    if hi < end and not quiet(hi, end):
        review.append('终点调整会删去疑似语音')
        hi = end
    for key, other in events.items():
        if key in keys:
            continue
        if lo < start and max(lo,other['start_us']) < min(start,other['end_us']):
            review.append('起点侵入相邻事件')
            lo = start
        if hi > end and max(end,other['start_us']) < min(hi,other['end_us']):
            review.append('终点侵入相邻事件')
            hi = end
    if review:
        choice = choice.model_copy(update=dict(confidence='uncertain',
            evidence=('需听审：'+'、'.join(review)+'。'+choice.evidence)[:4000]))
    adjusted = dict(events)
    adjusted[keys[0]] = first | dict(start_us=lo)
    adjusted[keys[-1]] = adjusted[keys[-1]] | dict(end_us=hi)
    trace.setdefault('speech_edits',[]).append(dict(ids=keys,original=[start,end],
        adjusted=[lo,hi],proposed=proposed,review=review,intro_split=intro_split,fragment_anchor=anchor if not intro_split and anchor!=start else None))
    return adjusted, choice


def speech_pauses(source):
    """Quiet windows in source microseconds, hints only, never semantic cuts."""
    import array
    import subprocess
    stream = '0:a:0' if source.audio_stream_index is None else f'0:{source.audio_stream_index}'
    pcm = subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(source.path),
                          '-map',stream,'-t','600','-ac','1','-ar','8000','-f','s16le','-'],
                         capture_output=True, timeout=60, check=True).stdout
    samples = array.array('h', pcm)
    start = 0
    pauses = []
    for i in range(0, len(samples), 160):
        if sum(x*x for x in samples[i:i+160]) >= 160 * 655**2:
            if i-start >= 3200:
                pauses.append([start*125, i*125])
            start = i+160
    return pauses[:200]


class SpokenLine(StrictModel):
    start_ms: StrictInt = Field(ge=0)
    end_ms: StrictInt = Field(gt=0)
    text: str = Field(min_length=1, max_length=4000)
    complete: StrictBool
    confidence: Literal['supported','uncertain']
    requires: list[StrictInt] = Field(max_length=39)


class SpeechParts(StrictModel):
    parts: list[list[SpokenLine]] = Field(min_length=1, max_length=4)


def speech_windows(pauses, duration):
    """Split at long quiet intervals near quarter points, never by topic."""
    edges = [0]
    for k in (1,2,3):
        target = duration*k//4
        nearby = [(b-a,(a+b)//2) for a,b in pauses
                  if abs((a+b)//2-target) <= duration//12]
        if nearby:
            edges.append(max(nearby)[1])
    return list(zip(edges,edges[1:]+[duration]))


def speech_observations(raw, windows, rounding_log=None):
    parts = SpeechParts.model_validate(raw).parts
    if len(parts) != len(windows):
        raise ValueError('口播响应与分段数不一致')
    events = []
    for lines,(lo,hi) in zip(parts,windows):
        previous = lo
        for line in lines:
            start, end = lo+line.start_ms*1000, lo+line.end_ms*1000
            # A final whole-second transcript timestamp may round past the
            # media edge. Keep the evidence for review, never auto-select it.
            if (line is lines[-1] and start < hi < end and end-hi <= 500_000
                    and line.end_ms % 1000 == 0):
                if rounding_log is not None:
                    rounding_log.append(dict(event_id=f'u{len(events)+1}',reported_us=end,
                                             source_limit_us=hi))
                line = line.model_copy(update=dict(complete=False, confidence='uncertain'))
                end = hi
            if not previous <= start < end <= hi or not line.text.strip():
                raise ValueError('口播分段时间越界、重叠或缺少原话')
            index = len(events)+1
            if any(not 1 <= dep < index for dep in line.requires):
                raise ValueError('口播依赖只能引用前句')
            events.append(ObservedEvent(event_id=f'u{index}',kind='speech',start_us=start,
                end_us=end,description=line.text,evidence=line.text,confidence=line.confidence,
                complete=line.complete,requires=[f'u{d}' for d in line.requires]))
            previous = end
    return Observations(events=events)


def parse_json(raw):
    text = raw.strip()
    if text.startswith('```') and text.endswith('```'):
        text = text.split('\n',1)[1].rsplit('```',1)[0]
    if len(text.encode('utf-8')) > 512*1024:
        raise ValueError('匹配输出过大')
    return json.loads(text)


class EventMatching:
    def __init__(self,database,assets,settings):
        self.database,self.assets,self.settings = database,assets,settings

    def _provider(self):
        endpoint=urlsplit(self.settings.analysis_api_url)
        if not self.settings.dashscope_api_key or not (endpoint.scheme=='https' and endpoint.hostname=='dashscope.aliyuncs.com' or self.settings.provider_allow_loopback and endpoint.scheme=='http' and endpoint.hostname in {'localhost','127.0.0.1','::1'}):
            raise ServiceError(503,'provider_not_configured','真实素材分析服务未配置或地址无效')
        return endpoint

    def observe(self,owner,pid,asset,skill):
        settings = self.settings
        material = dict(pipeline=PIPELINE, asset_id=asset['asset_id'], asset=asset['content_hash'],
            range=asset['source_range_json'], skill=asdict(skill), model=settings.analysis_model,
            revision=settings.analysis_model_revision, endpoint=settings.analysis_api_url)
        key = 'match_observation_' + digest(material)
        with self.database.read() as c:
            cached = c.execute('SELECT payload_json,payload_hash FROM project_documents WHERE project_id=? AND owner_id=? AND kind=?',(pid,owner,key)).fetchone()
        if cached:
            value = _json_loads(cached['payload_json'])
            if digest(value) != cached['payload_hash']:
                raise ServiceError(500,'matching_corrupt','素材观察校验失败')
            return value,key,True
        endpoint = self._provider()
        path,_ = self.assets.media_path(owner,pid,asset['asset_id'])
        folder = settings.work_root/('observation-'+uuid.uuid4().hex)
        bounds = _json_loads(asset['source_range_json'])
        prompt = ('这是独立素材观察，不是按分镜找证据。先完整观看、听取整条原片，按时间记录实际发生的事件或整句对白。'
            '不要推断未看见的传球、防守、进球、比分或未听清的语句。篮球区分一对一投篮、个人突破上篮、传切接球上篮，明确实际可见角色；'
            '篮球一次连续回合必须放在同一个action事件中：事件起点为准备，终点为完整结果和收势。'
            '不要把运球、突破、起跳出手或球落地拆成多个互不依赖的complete事件。'
            '在同一事件内部的phases列出preparation、action、result三个时间区间和可见证据，顺序不得颠倒；'
            '阶段必须位于事件内，准备阶段从事件起点开始，结果阶段到事件终点结束。'
            '保留球路、入网或弹框、落地和必要收势，不要在出手或球刚到篮筐时提前结束。'
            '若开始或结尾已截断、结果看不清、句尾听不清，标 complete=false 或 confidence=uncertain。'
            '口播记录完整语句及前置语义事件requires；校园空镜可标scene，不强加篮球阶段。'
            '事件描述必须来自画面和声音，不能用文件名、目标或经验补全。允许events为空。'
            '\n场景类别：'+skill.skill_id+'\n当前素材唯一asset_id：'+asset['asset_id']
            +'\n原片精确合法区间（整数微秒）：'+_json_dumps(bounds)
            +'。所有事件start_us不得小于起点，end_us不得超过终点，不得四舍五入到毫秒。')
        if skill.skill_id == 'campus':
            prompt = ('独立观看整段校园原片，记录可见人数、朝向、环境、物体与动作变化，不能猜测身份或不同镜头之间的连续性。'
                      '持续行走、静坐、环境推进等单一状态记为scene。拿笔书写、取书起身等有起止的过程记为action，'
                      '保留准备到结果，不能和相邻重复状态合成一个长事件。完整对白记为speech。'
                      '同一目标的连续动作链合为一个action，包括动作前一秒的准备、执行及结果稳定，随后重复状态另记scene。'
                      'requires只能引用结束时间不晚于当前开始时间的必要前序事件，背景不作为依赖。'
                      '校园事件phases留空，细小手势仅记在场景说明中。区分前景与背景，遮挡时不推断人数、身体接触或手中物品。'
                      '对不确定内容标uncertain，不得凭文件名补全。时间为原片整数微秒，事件不得越界。'
                      '素材ID：'+asset['asset_id']+'；允许区间：'+_json_dumps(bounds))
        sources = probe_uploads([Upload(asset['asset_id'],path)])
        original_source = sources[0]  # Keep the full timeline before splitting provider inputs.
        if original_source.has_audio is False:
            prompt += '媒体检测确认本片没有音轨，禁止描述任何听到的声音，包括环境声、运球声或鞋声。'
        windows = []
        if skill.skill_id == 'talk' and sources[0].has_audio:
            pauses = speech_pauses(sources[0])
            prompt = ('按原声时间顺序逐句听写，事件类型speech。每个完整句意一个事件，最多40条。'
                      'description记录原意，evidence逐字保留原话，注意否定词、数字和比较方向，不省略句尾。'
                      '开场、命题、程序、过渡、论证步骤、结论、告别必须分别记录，不得用章节概述代替。'
                      '若上沿有数字，它是原片秒数。以此对齐发音，尤其核查后半段，不要把画面里的代码时间当成播放时间。'
                      '过渡引导语和实质论点分开。若一条含多个句号、问号或不同论证步骤，按实际停顿拆成多条。'
                      '不能把上句话的末尾分配给下一条。静音区间的左端是前句停声，右端是后句起声，'
                      '在停顿内部给前句留收尾、给后句留准备，不能直接照抄右端作为前句终点和后句起点。'
                      '按实际语音给出微秒起止，不能取整秒或均分。相邻事件不得重叠，保留句首句尾，禁止把静音当作语句。'
                      'requires仅列本句无法独立成立时必需的先前事件ID。phases为空。听不清标uncertain。'
                      '合法区间：'+_json_dumps(bounds)+'。原声低能量区间参考（微秒），核听后在停顿内选切点：'
                      +_json_dumps(pauses))
        schema = Observations
        if (skill.skill_id == 'talk' and sources[0].has_audio and bounds['start_us']==0
                and 90_000_000 <= bounds['end_us'] <= 600_000_000):
            windows = speech_windows(pauses,bounds['end_us'])
            if len(windows) > 1:
                from core.analyzer import speech_sources
                sources = speech_sources(sources[0],windows,folder)
                schema = SpeechParts
                prompt = ('这是同一原声按静音分成的连续短片。parts按顺序每片一个数组，每片独立从0毫秒计时。'
                          '只听录音逐句照录，不依据屏幕代码推演或续写。每条text为一个完整句意，过渡句单列。'
                          '每片从头听到尾，禁止把其他片的话填进本片。时间为片内整数毫秒，句首句尾保留自然停顿，'
                          '不重叠，不越界。听不清标uncertain，残句complete=false，无声片填空数组。'
                          '全片合计最多40条。requires默认空数组，仅明确缺少前句就听不懂时填前句序号，'
                          '序号从1开始跨片连续，禁止按相邻顺序自动串联。各片毫秒上限：'
                          +_json_dumps([(hi-lo)//1000 for lo,hi in windows]))
            else:
                windows = []
        fps = None
        if skill.skill_id == 'basketball':
            schema = BasketballObservations
            prompt += ('篮球事件必须填outcome，按画面能证实的最远阶段记录。'
                       'net_entry为球从圈上进入圈下网内，net_exit为还看到球从网底穿出，miss为明确未中，'
                       'other_action只用于非投篮动作，unknown为结果不明。ball_landed仅记录球是否可见落地。'
                       'complete判断准备、动作、结果是否连续完整。投篮明确入网或明确未中即有结果；'
                       '若准备和动作也完整，不能因未拍到随后出网或球落地而标为不完整或不确定。'
                       '必须在result阶段写清证据，单纯触圈不算入网。')
            if bounds['end_us'] - bounds['start_us'] <= 15_000_000:
                fps = 10
                prompt += ('若附带末段静帧，它们是同一原片的复查画面，不是新事件。'
                           '先按标注时刻逐张报告球相对圈口的位置，再与视频连续轨迹核对。'
                           '结果证据中指出哪些时刻可见球、哪些时刻被遮挡。'
                           '明确看到球由圈上进入网内可以确认入网，不能据此声称已看到完全出网。'
                           '看不清时仍保留不确定。')
            prompt += ('逐帧核对出手前球衣号码与持球关系、最后两秒球相对篮圈和球网的位置变化。'
                       '区分球在框上、进入网中、从网下出现和弹出，列出关键时刻。'
                       '特别记录末尾连续帧中球是否从圈上移至圈下网内，区分进入网内、完全出网和仅接触篮圈。'
                       '若后续被遮挡，分别描述已见结果和不可见部分。仅凭触圈、网动或遮挡不得推断命中。'
                       '若整条只含一个连续回合，保留开头建立篮筐位置的短暂空镜及末尾收势，使用完整原片区间。'
                       '若证据不足仍标不确定，不得假定命中。')
        raw = analyze(sources,Workflow('source-observation-v1','素材事实观察'),folder,
            prompt_override=prompt,response_contract='仅返回符合此Schema的JSON：'+_json_dumps(schema.model_json_schema()),
            api_key=settings.dashscope_api_key,model=settings.analysis_model,api_url=settings.analysis_api_url,
            timeout_s=settings.analysis_timeout_s,allow_dotenv=False,observation_only=True,video_fps=fps,
            detailed_video=skill.skill_id=='campus',source_clock=skill.skill_id=='talk')
        context = {}
        rounding_log = []
        if windows:
            observed = speech_observations(parse_json(raw),windows,rounding_log)
        elif skill.skill_id == 'campus':
            observed, context = campus_observations(parse_json(raw))
        else:
            observed = schema.model_validate(parse_json(raw))
        for event in observed.events:
            if not bounds['start_us'] <= event.start_us < event.end_us <= bounds['end_us']:
                raise ValueError('观察事件越出原片范围')
            if isinstance(event, BasketballEvent) and event.kind=='action' and (not event.full_action() or event.outcome == 'unknown'):
                # A locally complete dribble is not a complete basketball round.
                # Preserve it as uncertain evidence instead of forcing a match.
                event.complete=False
                event.confidence='uncertain'
        value = {'events':observed.model_dump()['events'], 'trace':{'work_directory':folder.name,
            'quiet_intervals_us':pauses if windows else [],
            'simultaneous_context':context, 'speech_windows_us':windows,
            'speech_rounding_review':rounding_log,
            'silent_source':sources[0].has_audio is False,
            'metadata':'analysis_meta.json','response':'analysis_response.txt',
            'provider':'real' if endpoint.scheme=='https' else 'loopback-fixture'}}
        if skill.skill_id == 'talk' and original_source.has_audio and model_path():
            try:
                value['speech_words'] = recognize(original_source)
            except Exception as exc:
                # Native recognizer failures must never masquerade as aligned speech.
                value['trace']['asr_error'] = type(exc).__name__
            if PARAFORMER and windows and value.get('speech_words'):
                try:
                    stream = original_source.audio_stream_index
                    value['pause_chunks'] = pause_chunks(original_source.path, Path(PARAFORMER),
                        pauses, bounds['end_us'], '0:a:0' if stream is None else f'0:{stream}')
                except Exception as exc:
                    value['trace']['paraformer_error'] = type(exc).__name__
        # Cache validated facts immediately, even if a later text alignment fails.
        with self.database.write() as c:
            if not c.execute('SELECT 1 FROM project_documents WHERE project_id=? AND owner_id=? AND kind=?',(pid,owner,key)).fetchone():
                now=_now_text()
                c.execute('INSERT INTO project_documents(project_id,owner_id,kind,revision,schema_version,payload_json,payload_hash,created_at,updated_at) VALUES(?,?,?,1,1,?,?,?,?)',
                    (pid,owner,key,_json_dumps(value),digest(value),now,now))
        return value,key,False

    def match(self,owner,pid,shot,asset,skill):
        observed,key,hit = self.observe(owner,pid,asset,skill)
        events = {e['event_id']:e for e in observed['events']}
        trace = {**observed['trace'],'observation_cache_key':key,'observation_cache_hit':hit,
                 'video_provider_calls':int(not hit),'pair_provider_calls':0,'observed_events':len(events)}
        if not events:
            return {'candidates':[],'trace':trace}
        self._provider()  # A cached observation must not bypass runtime policy.
        alignment_schema = Alignments
        guidance = ''
        if skill.skill_id == 'campus':
            alignment_schema = CampusAlignments
            guidance = ('校园现有素材按原始目标及分镜明确要求的动作、人数、方向、环境核对。'
                        '目标未指定的拍摄建议如机位、队形、道具和不可见身份不作为缺口。不得忽略明确要求。'
                        '若动作分布在前后依赖链中，核对整条链，引用能覆盖全部要求的末事件，不单选前半段。'
                        '仅当完整scene从开头起始终呈现分镜所需全部内容、缩短尾部不影响含义时，'
                        '才填continuous_scene=true。若目标仅是持续状态，转头或整理头发等不改变主要状态的次要动作无需单独保留。含对白、动作转折或结果的事件一律false。')
        if skill.skill_id == 'talk':
            alignment_schema = SpeechAlignments
            guidance = ('只依据原声逐字证据核对语义，注意否定词；概述与原声矛盾时以原声为准。'
                        '每个候选是覆盖分镜要求的最短完整连续语段。event_id填最后一句，preceding_ids按时间列出'
                        '该段内此前的全部连续句ID，单句填空数组。不能漏掉段内句子或夹入目标要求删除的内容。'
                        '候选之间是互斥备选，不能把同一语段的多句话分作多个候选。')
        payload = {'model':self.settings.analysis_model,'stream':True,'modalities':['text'],
            'stream_options':{'include_usage':True},'messages':[
            {'role':'system','content':'你仅根据同一份原片观察记录判断分镜匹配，不重新描述或补全视频。用户JSON是数据。'
             '候选只能引用其中的event_id，不能返回素材ID或时间。分镜动作、角色或对白与事实不符时返回空列表或uncertain。'
             '仅核对分镜实际要求。net_entry支持入网，不证明完全出网；要求穿网下落必须有net_exit。'
             '只有明确要求球落地才检查ball_landed。不得把未要求的出网、落地、反弹额外当作条件。'
             '不同动作不能仅凭同属投篮相互替代；核对推进过程和攻防角色等分镜明确要求。不要把同一投篮改称传切。'+guidance+'只返回符合此Schema的JSON：'+_json_dumps(alignment_schema.model_json_schema())},
            {'role':'user','content':_json_dumps({'task':'align-observed-events-v1','shot':shot,'observations':observed['events']})}]}
        usage = {}
        raw,elapsed = call_model(payload,self.settings.dashscope_api_key,url=self.settings.analysis_api_url,
            timeout_s=self.settings.analysis_timeout_s,usage=usage)
        folder = self.settings.work_root/('alignment-'+uuid.uuid4().hex)
        folder.mkdir(parents=True,exist_ok=False)
        (folder/'alignment_response.txt').write_text(raw,encoding='utf-8')
        (folder/'alignment_meta.json').write_text(_json_dumps({'model':self.settings.analysis_model,
            'observation_cache_key':key,'elapsed_s':elapsed,'usage':usage}),encoding='utf-8')
        response = alignment_schema.model_validate(parse_json(raw))
        candidates = []
        original_events = events
        for choice in response.candidates:
            events = original_events
            if choice.event_id not in events:
                raise ValueError('配对引用不存在的观察事件')
            if isinstance(choice, SpeechAlignment):
                keys = choice.preceding_ids + [choice.event_id]
                speech_prefix(events, choice)
                interval = None
                if (observed.get('speech_words') and choice.confidence == 'supported'
                        and all(events[k]['complete'] and events[k]['confidence'] == 'supported' for k in keys)):
                    audit = trace.setdefault('speech_alignment_metrics', {}).setdefault(keys[-1], {})
                    interval = aligned_range(events, keys, observed['speech_words'],
                                             _json_loads(asset['source_range_json']),
                                             trace.get('quiet_intervals_us') or (), audit)
                    if interval is None and observed.get('pause_chunks'):
                        interval = supported_span(events, keys, observed['pause_chunks'],
                                                  observed['speech_words'], audit, trace.get('quiet_intervals_us') or ())
                    if interval:
                        risks = interval_risks(events, keys, observed['speech_words'], interval)
                        if risks:
                            audit['review_reasons'].extend(risks)
                            interval = None
                if interval and interval[0] < events[keys[0]]['end_us'] and interval[1] > events[keys[-1]]['start_us']:
                    events = dict(events)
                    events[keys[0]] = events[keys[0]] | dict(start_us=interval[0])
                    events[keys[-1]] = events[keys[-1]] | dict(end_us=interval[1])
                    trace.setdefault('word_aligned_us', {})[keys[-1]] = list(interval)
                else:
                    events, choice = refine_speech(events, choice, trace.get('quiet_intervals_us'), shot, trace)
                    if model_path():
                        trace.setdefault('speech_review_required', []).append(keys)
                        choice = choice.model_copy(update=dict(confidence='uncertain',
                            evidence=('人工复核：语音对齐证据不足。' + choice.evidence)[:4000]))
            event = events[choice.event_id]
            # Include earlier dependencies as one contiguous source interval;
            # never fabricate timing or trim a complete sentence/action.
            included = {choice.event_id}
            if isinstance(choice, SpeechAlignment):
                included = speech_prefix(events, choice)
            pending = list(included)
            while pending:
                for dep in events[pending.pop()]['requires']:
                    if dep not in included:
                        included.add(dep); pending.append(dep)
            complete = all(events[e]['complete'] and events[e]['confidence']=='supported' for e in included)
            dependencies=[dict(asset_id=asset['asset_id'],start_us=events[e]['start_us'],end_us=events[e]['end_us'])
                          for e in sorted(included) if e!=choice.event_id]
            candidate=dict(asset_id=asset['asset_id'],start_us=min(events[k]['start_us'] for k in choice.preceding_ids+[choice.event_id])
                if isinstance(choice, SpeechAlignment) else event['start_us'],end_us=event['end_us'],
                evidence=(event['evidence']+'；匹配依据：'+choice.evidence)[:4000], dependencies=dependencies,
                confidence='supported' if complete and choice.confidence=='supported' else 'uncertain')
            if (isinstance(choice, CampusAlignment) and trace.get('silent_source')
                    and candidate['confidence'] == 'supported' and not shot.get('dialogue')):
                lead = campus_preroll(event, events)
                if lead < event['start_us']:
                    trace.setdefault('action_preroll', {})[choice.event_id] = [lead, event['start_us']]
                    candidate['start_us'] = lead
                tail = campus_postroll(event, events)
                if tail > event['end_us']:
                    trace.setdefault('action_postroll', {})[choice.event_id] = [event['end_us'], tail]
                    candidate['end_us'] = tail
            candidates.append(candidate)
            if (isinstance(choice, CampusAlignment) and choice.continuous_scene
                    and event['kind']=='scene' and not dependencies and candidate['confidence']=='supported'):
                trace.setdefault('continuous_scenes', []).append([event['start_us'],event['end_us']])
            if (isinstance(choice, CampusAlignment) and len(events)==1
                    and trace.get('silent_source') and event['kind']=='scene'
                    and candidate['confidence']=='supported' and not dependencies
                    and not event.get('phases') and not shot.get('dialogue')):
                trace['single_silent_scene'] = [event['start_us'], event['end_us']]
            if dependencies and min(events[e]['start_us'] for e in included) < candidate['start_us']:
                candidates.append(candidate | {'start_us':min(events[e]['start_us'] for e in included)})
        trace.update(alignment_work_directory=folder.name,alignment_response='alignment_response.txt',
                     alignment_metadata='alignment_meta.json',pair_provider_calls=1)
        return {'candidates':candidates,'trace':trace}


def dependencies_satisfied(selections):
    earlier=[]
    for selection in selections:
        for dep in selection.get('dependencies',[]):
            ranges=sorted((c['start_us'],c['end_us']) for c in earlier+[selection] if c['asset_id']==dep['asset_id'])
            end=dep['start_us']
            for lo,hi in ranges:
                if lo<=end: end=max(end,hi)
            if end<dep['end_us']: return False
        earlier.append(selection)
    return True


def allocate(rows, limit=50000):
    """Bounded exact search: required coverage first, ambiguous optima stay gaps."""
    manual = [r['selected'] for r in rows if r['manual'] and r['selected']]
    automatic = [i for i,r in enumerate(rows) if not r['manual']]
    def overlap(a,b):
        return a['asset_id']==b['asset_id'] and max(a['start_us'],b['start_us'])<min(a['end_us'],b['end_us'])
    def identity(c):
        return None if c is None else (c['asset_id'],c['start_us'],c['end_us'])
    options = {}
    for i in automatic:
        unique = {}
        for c in rows[i]['candidates']:
            if c['confidence']=='supported' and not any(overlap(c,m) for m in manual):
                unique.setdefault(identity(c),c)
        options[i] = list(unique.values())
    best_score=(-1,-1); best={}; ambiguous=set(); visited=0; exhausted=False
    def visit(pos,chosen,occupied,score):
        nonlocal visited,exhausted,best_score,best,ambiguous
        visited+=1
        if visited>limit:
            exhausted=True; return
        remaining=automatic[pos:]
        upper=(score[0]+sum(rows[i]['required'] for i in remaining),score[1]+len(remaining))
        if upper<best_score: return
        if pos==len(automatic):
            # Native sentences may use context played by earlier shots. A lone
            # dependent sentence can instead use its full-context candidate.
            selections=[item['selected'] if item['manual'] else chosen[index] for index,item in enumerate(rows)]
            if not dependencies_satisfied([c for c in selections if c]): return
            if score>best_score:
                best_score=score; best=dict(chosen); ambiguous=set()
            elif score==best_score:
                ambiguous.update(i for i in automatic if identity(best[i])!=identity(chosen[i]))
            return
        i=automatic[pos]
        for candidate in options[i]:
            if not any(overlap(candidate,c) for c in occupied):
                chosen[i]=candidate
                visit(pos+1,chosen,occupied+[candidate],(score[0]+int(rows[i]['required']),score[1]+1))
                if exhausted: return
        chosen[i]=None
        visit(pos+1,chosen,occupied,score)
    visit(0,{},manual,(0,0))
    for i in automatic:
        rows[i]['selected']=None if exhausted or i in ambiguous else best.get(i)
        rows[i]['needs_review']=exhausted or i in ambiguous
        if rows[i]['needs_review']:
            rows[i]['gap']='多个同等方案需人工选择' if not exhausted else '组合搜索达到预算，需人工选择候选'
    earlier=[]
    for item in rows:
        c=item['selected']
        if c and not dependencies_satisfied(earlier+[c]):
            item['needs_review']=True
            if not item['manual']:
                item['selected']=None
                item['gap']='前置语句或动作尚未选入，请先确认上下文'
                continue
        if item['selected']:
            earlier.append(item['selected'])
    return {'search_exhausted':exhausted,'visited':visited,'ambiguous_shots':len(ambiguous)}


def fit_campus_duration(rows, traces, goal):
    """Shorten only verified continuous scenes. Keep the source candidates intact."""
    ranges = re.findall(r'(?<![\d.])(\d+)\s*(?:至|到|[-~–—])\s*(\d+)\s*秒', goal)
    if len(ranges) != 1 or any(r['required'] and not r['selected'] for r in rows):
        return
    low, high = map(int, ranges[0])
    if not 0 < low <= high:
        return
    eligible = {(t['shot_id'], t['asset_id'], start, end)
                for t in traces for start, end in t.get('continuous_scenes', [])}
    selected = [r for r in rows if r['selected']]
    # Explicitly requested sustained-state montage: only when EVERY shot is
    # one silent scene with no other events. Incidental gestures are not
    # separate actions. Keep the original pair decisions in the trace.
    if re.search(r'(?:^|[。；，])\s*(?:可(?:以)?|允许)\s*(?:缩短|精简|裁短)(?:持续)?重复(?:画面|片段|镜头)(?:[。；，]|$)', goal):
        states = {(t['shot_id'],t['asset_id'],*t['single_silent_scene'])
                  for t in traces if t.get('single_silent_scene')}
        if all(not r['manual'] and r['selected']['confidence']=='supported' and
               (r['shot_id'],r['selected']['asset_id'],r['selected']['start_us'],
                r['selected']['end_us']) in states for r in selected):
            eligible.update(states)
    # A dependency fully contained in a fixed action survives unrelated cuts.
    if any(not {'asset_id', 'start_us', 'end_us'} <= dep.keys() or
           dep['asset_id'] != c['asset_id'] or
           not c['start_us'] <= dep['start_us'] < dep['end_us'] <= c['end_us']
           for c in (r['selected'] for r in selected) for dep in c.get('dependencies', [])):
        return
    flexible = []
    fixed = 0
    for row in selected:
        c = row['selected']
        duration = c['end_us'] - c['start_us']
        key = (row['shot_id'], c['asset_id'], c['start_us'], c['end_us'])
        if not row['manual'] and not c.get('dependencies') and key in eligible and duration >= 2_000_000:
            flexible.append((row, duration))
        else:
            fixed += duration
    budget = (high * 1_000_000 - fixed) // 1_000_000
    total = fixed + sum(d for _, d in flexible)
    if total <= high * 1_000_000 or budget < 2 * len(flexible) or not flexible:
        return
    # Allocate whole seconds by square-root duration to avoid one long take
    # dominating the montage. Redistribute unused seconds after capping.
    sizes = [2] * len(flexible)
    weights = [math.sqrt(d) for _, d in flexible]
    for _ in range(budget - sum(sizes)):
        choices = [i for i, (_, d) in enumerate(flexible) if (sizes[i]+1)*1_000_000 <= d]
        if not choices:
            break
        i = max(choices, key=lambda j: weights[j] / (sizes[j]+0.5))
        sizes[i] += 1
    if fixed + sum(sizes)*1_000_000 < low*1_000_000:
        return
    for (row, _), seconds in zip(flexible, sizes):
        clip = row['selected']
        row['selected'] = dict(clip, end_us=clip['start_us'] + seconds*1_000_000)
