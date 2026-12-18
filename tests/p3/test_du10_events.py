"""Offline event-pipeline regression; no fixture is real content acceptance."""
import json
from dataclasses import replace
import pytest
from pydantic import ValidationError
from test_du09 import context,seed,command
from test_du10 import upload,cmd
from server.matching_events import Observations, allocate
from server.services import ServiceError


def event(**kw):
    value=dict(event_id='e1',kind='action',start_us=0,end_us=1500000,
        description='fixture complete action',evidence='fixture-only',confidence='supported',complete=True,requires=[]) | kw
    if value['kind']=='action' and 'phases' not in value:
        start,end=value['start_us'],value['end_us']
        step=(end-start)//3
        value['phases']=[dict(kind=kind,start_us=lo,end_us=hi,evidence='fixture phase')
            for kind,lo,hi in [('preparation',start,start+step),('action',start+step,start+2*step),('result',start+2*step,end)]]
    return value


@pytest.fixture
def engine(context,tmp_path,monkeypatch):
    import server.matching_events as module
    _,owner,pid,plan=seed(context)
    a=upload(context,tmp_path)
    service=context[0].state.matching_service
    service.events.settings=replace(service.settings,dashscope_api_key='fixture-only')
    calls={'video':[],'text':[]}
    def observe(sources,*args,**kw):
        assert kw['observation_only'] is True
        assert '分镜数据' not in kw['prompt_override']
        calls['video'].append(sources[0].source_id)
        return json.dumps({'events':[event()]})
    def align(payload,*args,**kw):
        task=json.loads(payload['messages'][1]['content'])
        assert task['task']=='align-observed-events-v1'
        assert 'video_url' not in json.dumps(payload)
        calls['text'].append(task)
        return json.dumps({'candidates':[{'event_id':'e1','confidence':'supported','evidence':'fixture alignment'}]}),0.1
    monkeypatch.setattr(module,'analyze',observe)
    monkeypatch.setattr(module,'call_model',align)
    with service.database.read() as c:
        asset=dict(c.execute('SELECT * FROM assets WHERE asset_id=?',(a['asset_id'],)).fetchone())
    return service,owner,pid,plan,asset,calls,module


def test_observation_cache_semantic_edit_and_pickup_counts(engine,context,tmp_path):
    service,owner,pid,plan,asset,calls,_=engine
    r=service.execute(owner,pid,cmd())
    assert (r.video_provider_calls,r.pair_provider_calls,r.provider_calls)==(1,3,4)
    assert len(calls['video'])==1 and r.video_cache_hits==2
    r=service.execute(owner,pid,cmd(1))
    assert r.cache_hits==r.pair_cache_hits==3 and r.provider_calls==0
    service.shooting.execute(owner,pid,command('edit',1,patches=[{'kind':'shot','id':plan['storyboard_shots'][0]['id'],'changes':{'action':'fixture changed action'}}]))
    r=service.execute(owner,pid,cmd(2,plan=2))
    assert (r.video_provider_calls,r.pair_provider_calls,r.video_cache_hits,r.pair_cache_hits)==(0,1,1,2)
    upload(context,tmp_path,'pickup.mp4')
    r=service.execute(owner,pid,cmd(3,plan=2))
    assert (r.video_provider_calls,r.pair_provider_calls,r.pair_cache_hits,r.provider_calls)==(1,3,3,4)
    assert len(calls['video'])==2 and len(calls['text'])==7


@pytest.mark.parametrize('change',[{'confidence':'uncertain'},{'complete':False}])
def test_alignment_cannot_promote_uncertain_or_incomplete_event(engine,monkeypatch,change):
    service,owner,pid,plan,asset,calls,module=engine
    monkeypatch.setattr(module,'analyze',lambda *a,**kw:json.dumps({'events':[event(**change)]}))
    r=service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,__import__('core.scene',fromlist=['load_skills']).load_skills()['basketball'])
    assert r['candidates'][0]['confidence']=='uncertain'
    assert r['candidates'][0]['end_us']==1500000


def test_unknown_event_rejected_and_valid_observations_survive_text_failure(engine,monkeypatch):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    def bad(*a,**kw):
        return '{"candidates":[{"event_id":"invented","confidence":"supported","evidence":"bad"}]}',0.1
    monkeypatch.setattr(module,'call_model',bad)
    for _ in range(2):
        with pytest.raises(ValueError,match='不存在'):
            service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['basketball'])
    assert len(calls['video'])==1


def test_dependency_includes_full_prior_sentence(engine,monkeypatch):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    events=[event(kind='speech',end_us=800000),event(event_id='e2',kind='speech',start_us=800000,end_us=1600000,requires=['e1'])]
    monkeypatch.setattr(module,'analyze',lambda *a,**kw:json.dumps({'events':events}))
    monkeypatch.setattr(module,'call_model',lambda *a,**kw:('{"candidates":[{"event_id":"e2","confidence":"supported","evidence":"fixture"}]}',0.1))
    r=service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['talk'])
    assert r['candidates'][0]['start_us']==800000 and r['candidates'][0]['end_us']==1600000
    assert r['candidates'][0]['dependencies']==[dict(asset_id=asset['asset_id'],start_us=0,end_us=800000)]
    assert r['candidates'][1]['start_us']==0 and r['candidates'][1]['end_us']==1600000


def test_observation_rejects_future_dependency_and_range_overrun(engine,monkeypatch):
    from core.scene import load_skills
    with pytest.raises(ValidationError):
        Observations(events=[event(requires=['e2']),event(event_id='e2',start_us=1500000,end_us=2000000)])
    service,owner,pid,plan,asset,calls,module=engine
    monkeypatch.setattr(module,'analyze',lambda *a,**kw:json.dumps({'events':[event(end_us=3000000)]}))
    with pytest.raises(ValueError,match='越出'):
        service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['basketball'])


def candidate(asset,start=0,end=100):
    return dict(asset_id=asset,start_us=start,end_us=end,evidence='fixture',confidence='supported')


def row(candidates,**kw):
    return dict(required=True,manual=False,selected=None,candidates=candidates,needs_review=False,gap='') | kw


def test_global_allocation_reassigns_flexible_shot_instead_of_greedy_duplicate():
    a,b=candidate('a'),candidate('b')
    rows=[row([a,b]),row([a])]
    allocate(rows)
    assert [r['selected']['asset_id'] for r in rows]==['b','a']


def test_global_tie_is_gap_and_input_order_does_not_pick_random_uuid():
    a,b=candidate('uuid-a'),candidate('uuid-b')
    for options in ([a,b],[b,a]):
        rows=[row(options)]
        allocate(rows)
        assert rows[0]['selected'] is None and rows[0]['needs_review']


def test_manual_null_and_interval_are_fixed_and_required_precedes_optional():
    a=candidate('a')
    rows=[row([],manual=True,selected=a),row([a]),row([candidate('b')],manual=True)]
    allocate(rows)
    assert rows[0]['selected']==a and rows[1]['selected'] is None and rows[2]['selected'] is None
    rows=[row([a],required=False),row([a])]
    allocate(rows)
    assert rows[0]['selected'] is None and rows[1]['selected']==a


def test_search_budget_never_reports_partial_solution_as_optimal():
    rows=[row([candidate('a')])]
    assert allocate(rows,limit=1)['search_exhausted']
    assert rows[0]['selected'] is None and rows[0]['needs_review']


def test_context_can_play_in_earlier_shot_or_in_one_combined_clip():
    first=candidate('a',0,100)
    second=candidate('a',100,200) | {'dependencies':[dict(asset_id='a',start_us=0,end_us=100)]}
    combined=second | {'start_us':0}
    rows=[row([first]),row([second,combined])]
    allocate(rows)
    assert [r['selected']['start_us'] for r in rows]==[0,100]
    rows=[row([second,combined])]
    allocate(rows)
    assert rows[0]['selected']['start_us']==0


def test_clearing_ambiguous_context_also_clears_dependent_choice():
    second=candidate('a',200,300) | {'dependencies':[dict(asset_id='a',start_us=0,end_us=100)]}
    rows=[row([candidate('a',0,100),candidate('a',0,150)],required=False),row([second])]
    allocate(rows)
    assert rows[0]['selected'] is None and rows[1]['selected'] is None
    assert rows[1]['needs_review']


def test_cached_observation_cannot_bypass_disabled_loopback(engine,monkeypatch):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    service.events.settings=replace(service.events.settings,analysis_api_url='http://127.0.0.1:19091/analysis',provider_allow_loopback=True)
    service.events.observe(owner,pid,asset,load_skills()['basketball'])
    service.events.settings=replace(service.events.settings,provider_allow_loopback=False)
    with pytest.raises(ServiceError) as error:
        service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['basketball'])
    assert error.value.code=='provider_not_configured'
    assert len(calls['video'])==1 and not calls['text']


def test_basketball_phase_fragment_cannot_become_complete_round(engine,monkeypatch):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    monkeypatch.setattr(module,'analyze',lambda *a,**kw:json.dumps({'events':[event(phases=[])]}))
    result=service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['basketball'])
    assert result['candidates'][0]['confidence']=='uncertain'
    observed=calls['text'][0]['observations'][0]
    assert not observed['complete'] and observed['confidence']=='uncertain'


def test_action_phase_ranges_and_order_are_validated():
    assert Observations(events=[event()]).events[0].full_action()
    bad=event()
    bad['phases'][2]['end_us']=bad['end_us']+1
    with pytest.raises(ValidationError,match='阶段'):
        Observations(events=[bad])
    bad=event()
    bad['phases'][0]['kind']='result'
    with pytest.raises(ValidationError,match='阶段'):
        Observations(events=[bad])


def test_scene_and_speech_do_not_require_basketball_phases():
    for kind in ('scene','speech'):
        assert Observations(events=[event(kind=kind)]).events[0].complete


def test_incomplete_alignment_preserves_observation_and_stops(engine, monkeypatch):
    from core.analyzer import ProviderStreamError
    service, owner, pid, _, _, calls, module = engine
    original = module.call_model

    def interrupted(*args, **kwargs):
        raise ProviderStreamError('partial')

    monkeypatch.setattr(module, 'call_model', interrupted)
    with pytest.raises(ServiceError) as error:
        service.execute(owner, pid, cmd())
    assert error.value.code == 'matching_stream_incomplete'
    assert error.value.status_code == 502
    monkeypatch.setattr(module, 'call_model', original)
    result = service.execute(owner, pid, cmd())
    assert len(calls['video']) == 1
    assert result.video_provider_calls == 0


@pytest.mark.parametrize('outcome,complete,confidence,expected', [
    ('net_entry', True, 'supported', 'supported'),
    ('net_exit', True, 'supported', 'supported'),
    ('unknown', True, 'supported', 'uncertain'),
    ('net_entry', False, 'supported', 'uncertain'),
    ('net_entry', True, 'uncertain', 'uncertain'),
])
def test_result_does_not_require_ball_landing(engine, monkeypatch, outcome, complete, confidence, expected):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    def observe(*args,**kwargs):
        assert 'ball_landed' in kwargs['response_contract']
        return json.dumps({'events':[event(outcome=outcome,ball_landed=False,
                                           complete=complete,confidence=confidence)]})
    monkeypatch.setattr(module,'analyze',observe)
    result=service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['basketball'])
    assert result['candidates'][0]['confidence']==expected
    assert calls['text'][0]['observations'][0]['outcome']==outcome


def test_scene_budget_keeps_originals_and_never_uses_annotations():
    from server.matching_events import fit_campus_duration
    rows, traces = [], []
    for i, end in enumerate([12133333,20100000,13033333]):
        candidate = dict(asset_id=str(i), start_us=0, end_us=end)
        rows.append(dict(shot_id=i,manual=False,required=True,selected=candidate,candidates=[candidate]))
        traces.append(dict(shot_id=i,asset_id=str(i),continuous_scenes=[[0,end]]))
    fit_campus_duration(rows,traces,'制作15至25秒校园短片')
    assert [row['selected']['end_us'] for row in rows] == [7000000,10000000,8000000]
    assert rows[1]['candidates'][0]['end_us']==20100000


def test_scene_budget_preserves_manual_action_and_dependencies():
    from server.matching_events import fit_campus_duration
    rows = [dict(shot_id=i, manual=i==0, required=True,
                 selected=dict(asset_id=i,start_us=0,end_us=10000000)) for i in range(3)]
    traces = [dict(shot_id=i,asset_id=i,continuous_scenes=[[0,10000000]]) for i in (0,2)]
    rows[1]['selected']['dependencies']=[{'asset_id':2}]
    fit_campus_duration(rows,traces,'20至25秒')
    assert rows[2]['selected']['end_us']==10000000
    rows[1]['selected']['dependencies']=[]
    fit_campus_duration(rows,traces,'20至25秒')
    assert [r['selected']['end_us'] for r in rows]==[10000000,10000000,5000000]


@pytest.mark.parametrize('kind,eligible', [('scene', True), ('action', False), ('speech', False)])
def test_campus_edit_goal_and_repeatability(engine,monkeypatch,kind,eligible):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    def observation(*args,**kw):
        assert '独立观看' in kw['prompt_override']
        assert 'SHOT_ONLY' not in kw['prompt_override']
        return json.dumps({'events':[event(kind=kind)]})
    def alignment(payload,*args,**kw):
        data=json.loads(payload['messages'][1]['content'])
        assert data['shot']['editing_goal']=='SHOT_ONLY'
        return json.dumps({'candidates':[dict(event_id='e1', confidence='supported',
                                               evidence='test',continuous_scene=True)]}),0.1
    monkeypatch.setattr(module,'analyze',observation)
    monkeypatch.setattr(module,'call_model',alignment)
    shot=dict(plan['storyboard_shots'][0],editing_goal='SHOT_ONLY')
    result=service._analyze_pair(owner,pid,shot,asset,load_skills()['campus'])
    assert bool(result['trace'].get('continuous_scenes')) is eligible


def test_uncertain_fragment_does_not_reject_whole_scene(engine, monkeypatch):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    partial = event(event_id='partial',confidence='uncertain',complete=False,
                    phases=[event()['phases'][1]])
    scene = event(kind='scene')
    def observe(*args,**kwargs):
        assert kwargs['detailed_video']
        return json.dumps({'events':[scene,partial]})
    monkeypatch.setattr(module,'analyze',observe)
    monkeypatch.setattr(module,'call_model',lambda *args,**kwargs:(json.dumps({'candidates':[
        dict(event_id=e['event_id'],confidence='supported',evidence='fixture')
        for e in [scene,partial]]}),0))
    result=service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['campus'])
    assert [c['confidence'] for c in result['candidates']]==['supported','uncertain']
    for changes in [dict(complete=True),dict(confidence='supported'),
                    dict(phases=[event()['phases'][2],event()['phases'][0]]),
                    dict(phases=[dict(event()['phases'][1],end_us=9999999)])]:
        with pytest.raises(ValidationError):
            Observations(events=[scene,partial|changes])


@pytest.mark.parametrize('case', ['allowed', 'negative', 'manual', 'multi', 'uncertain'])
def test_silent_montage_requires_explicit_permission_and_complete_evidence(case):
    from server.matching_events import fit_campus_duration
    rows = [dict(shot_id=i, manual=False, required=True,
                 selected=dict(asset_id=i, start_us=0, end_us=10000000,
                               confidence='supported')) for i in range(3)]
    traces = [dict(shot_id=i, asset_id=i, single_silent_scene=[0,10000000]) for i in range(3)]
    if case == 'manual':
        rows[0]['manual'] = True
    if case == 'multi':
        traces.pop()
    if case == 'uncertain':
        rows[1]['selected']['confidence'] = 'uncertain'
    goal = '20至25秒。' + ('不' if case == 'negative' else '') + '可缩短持续重复画面。'
    fit_campus_duration(rows, traces, goal)
    assert sum(r['selected']['end_us'] for r in rows) == (25000000 if case == 'allowed' else 30000000)


def test_campus_context_does_not_erase_action_chain():
    from server.matching_events import campus_observations
    def event(name, kind, start, end, refs):
        return dict(event_id=name, kind=kind, start_us=start, end_us=end, requires=refs,
                    confidence='supported', complete=True, description=name, evidence=name)
    scene = event('room','scene',0,12,[])
    first = event('pick','action',0,6,['room'])
    last = event('stand','action',6,10,['pick'])
    observed, context = campus_observations(dict(events=[scene, first, last]))
    assert context == {'pick':['room']}
    assert observed.events[-1].requires == ['pick']
    for change in (dict(end_us=5), dict(kind='action'), dict(confidence='uncertain'),
                   dict(complete=False), dict(requires=['pick'])):
        with pytest.raises(ValidationError):
            campus_observations(dict(events=[scene | change, first, last]))


def test_budget_keeps_self_contained_action_chain_intact():
    from server.matching_events import fit_campus_duration
    action = dict(asset_id=1, start_us=0, end_us=10000000,
                  dependencies=[dict(asset_id=1,start_us=0,end_us=6000000)])
    rows = [dict(shot_id=i,manual=False,required=True,selected=clip) for i,clip in
            enumerate([dict(asset_id=0,start_us=0,end_us=16000000),action])]
    fit_campus_duration(rows,[dict(shot_id=0,asset_id=0,continuous_scenes=[[0,16000000]])],
                        '15至20秒')
    assert rows[0]['selected']['end_us'] == 10000000
    assert rows[1]['selected'] == action


def test_speech_span_cannot_skip_or_reorder_sentences():
    from server.matching_events import SpeechAlignment, speech_prefix
    events = {k: event(kind='speech', event_id=k, start_us=i*1000000,
                       end_us=i*1000000+800000) for i,k in enumerate('abc')}
    choice = SpeechAlignment(event_id='c', preceding_ids=['a','b'],
                             confidence='supported', evidence='fixture')
    assert speech_prefix(events,choice) == set('abc')
    for refs in (['a'],['b','a'],['x','b'],['c']):
        with pytest.raises(ValueError):
            speech_prefix(events,choice.model_copy(update={'preceding_ids':refs}))
    events['b']['kind'] = 'scene'
    with pytest.raises(ValueError):
        speech_prefix(events,choice)


def test_speech_span_includes_each_sentence_and_retains_uncertainty(engine, monkeypatch):
    from core.scene import load_skills
    service,owner,pid,plan,asset,calls,module=engine
    events = [event(kind='speech',end_us=800000,confidence='uncertain'),
              event(event_id='e2',kind='speech',start_us=800000,end_us=1600000)]
    monkeypatch.setattr(module,'analyze',lambda *a,**kw:json.dumps({'events':events}))
    monkeypatch.setattr(module,'call_model',lambda *a,**kw:('{"candidates":[{"event_id":"e2","preceding_ids":["e1"],"confidence":"supported","evidence":"fixture"}]}',0.1))
    result=service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['talk'])
    clip, = result['candidates']
    assert (clip['start_us'],clip['end_us'],clip['confidence']) == (0,1600000,'uncertain')


def test_campus_preroll_cannot_cross_speech_or_a_prior_action():
    from server.matching_events import campus_preroll
    action = event(kind='action',start_us=3000000,end_us=5000000,requires=[])
    prev = event(kind='scene',start_us=0,end_us=3000000,requires=[])
    events = {'previous':prev,'action':action}
    assert campus_preroll(action,events) == 2000000
    for kind in ('action','speech'):
        other = event(kind=kind,start_us=2100000,end_us=2900000)
        assert campus_preroll(action,events | {'other':other}) == 3000000
    prev['confidence'] = 'uncertain'
    assert campus_preroll(action,events) == 3000000


def test_campus_postroll_needs_a_supported_adjacent_state():
    from server.matching_events import campus_postroll
    action = event(event_id='a',kind='action',start_us=0,end_us=2000000)
    state = event(kind='scene',start_us=2000000,end_us=4000000,requires=['a'])
    events = {'a':action,'b':state}
    assert campus_postroll(action,events) == 2500000
    for change in (dict(requires=['other']), dict(kind='speech'), dict(complete=False),
                   dict(start_us=2100000), dict(confidence='uncertain')):
        assert campus_postroll(action,events | {'b':state | change}) == 2000000


def test_speech_windows_use_only_quiet_intervals():
    from server.matching_events import speech_windows
    assert speech_windows([],120000000) == [(0,120000000)]
    assert speech_windows([(29000000,31000000),(59900000,60100000)],120000000) == [
        (0,30000000),(30000000,60000000),(60000000,120000000)]


def test_speech_parts_recover_local_time_and_dependencies():
    from server.matching_events import speech_observations
    windows = [(0,30000000),(30000000,60000000)]
    line = dict(start_ms=500,end_ms=2000,text='原话',complete=True,
                requires=[],confidence='supported')
    data = dict(parts=[[line],[line | dict(requires=[1])]])
    observed = speech_observations(data,windows)
    assert observed.events[1].start_us == 30500000
    assert observed.events[1].end_us == 32000000
    assert observed.events[1].requires == ['u1']
    for parts in ([[line]], [[line,line],[]], [[],[line | dict(end_ms=30001)]],
                  [[line],[line | dict(requires=[2])]], [[line],[line | dict(text=' ')]]):
        with pytest.raises(ValueError):
            speech_observations(dict(parts=parts),windows)


def test_speech_refinement_keeps_verified_verdict_and_original_evidence():
    from server.matching_events import SpeechAlignment, refine_speech
    events = {'a':event(event_id='a',kind='speech',start_us=1000000,end_us=4000000),
              'b':event(event_id='b',kind='speech',start_us=4000000,end_us=5500000,
                        evidence='因此这不可能。')}
    choice = SpeechAlignment(event_id='a',confidence='supported',evidence='推理')
    pauses = [[800000,1200000],[5300000,5900000]]
    shot = {'purpose':'总结结论'}
    trace = {}
    adjusted, selected = refine_speech(events,choice,pauses,shot,trace)
    assert selected.preceding_ids == ['a'] and selected.event_id == 'b'
    assert adjusted['a']['start_us'] == 1100000 and adjusted['b']['end_us'] == 5400000
    assert events['a']['start_us'] == 1000000 and choice.event_id == 'a'
    assert refine_speech(events,choice,pauses,{}, {})[1].event_id == 'a'
    for change in (dict(complete=False),dict(confidence='uncertain'),dict(requires=['other'])):
        changed = events | {'b':events['b'] | change}
        assert refine_speech(changed,choice,pauses,shot,{})[1].event_id == 'a'


def test_speech_intro_needs_both_discourse_marker_and_pause():
    from server.matching_events import SpeechAlignment, refine_speech
    events = {'a':event(event_id='a',kind='speech',start_us=1000000,end_us=9000000,
                        evidence='我们先来看，就是下面这一条规则。')}
    choice = SpeechAlignment(event_id='a',confidence='supported',evidence='规则')
    pauses = [[3700000,4200000]]
    for purpose,quiet,expected in [('讲解规则',pauses,4100000),('保留开场',pauses,1000000),
                                   ('讲解规则',[],1000000)]:
        result,_ = refine_speech(events,choice,quiet,{'purpose':purpose},{})
        assert result['a']['start_us'] == expected


def test_speech_fragment_uses_relative_timing_and_preserves_other_boundaries():
    from server.matching_events import speech_onset_after_fragment
    for offset in (0, 71000000):
        before = event(kind='speech', start_us=offset, end_us=offset+10000000,
                       complete=False, confidence='supported', requires=[], evidence='文'*20)
        current = event(kind='speech', start_us=offset+10000000, end_us=offset+22000000,
                        requires=[], evidence='字'*60)
        pauses = [(offset+4200000, offset+5600000), (offset+8500000, offset+9800000)]
        assert speech_onset_after_fragment(before,current,pauses) == offset+5600000
        for change in (dict(complete=True),dict(confidence='uncertain'),dict(kind='scene'),
                       dict(requires=['other']),dict(evidence='文'*50)):
            assert speech_onset_after_fragment(before | change,current,pauses) == current['start_us']
        assert speech_onset_after_fragment(before,current,[]) == current['start_us']
        assert speech_onset_after_fragment(before,current | dict(requires=['prior']),pauses) == current['start_us']


@pytest.mark.parametrize('pauses', [
    [[1500000,2000000]], [[5100000,5600000]],
    [[1500000,2000000],[5100000,5600000]],
])
def test_speech_rejects_partial_neighbour_and_voiced_tail(pauses):
    from server.matching_events import SpeechAlignment, refine_speech
    events = {key:event(event_id=key,kind='speech',start_us=i*3000000,
                        end_us=(i+1)*3000000) for i,key in enumerate('ab')}
    choice = SpeechAlignment(event_id='b',confidence='supported',evidence='fixture')
    trace = {}
    adjusted, selected = refine_speech(events,choice,pauses,{},trace)
    assert adjusted == events
    assert selected.confidence == 'uncertain'
    assert trace['speech_edits'][0]['review']
    assert choice.confidence == 'supported'


def test_speech_does_not_trim_negation_before_discourse_marker():
    from server.matching_events import SpeechAlignment, refine_speech
    events = {'a':event(event_id='a',kind='speech',start_us=0,end_us=6000000,
                        evidence='我们不能这样理解，就是只看价格。')}
    choice = SpeechAlignment(event_id='a',confidence='supported',evidence='原话')
    adjusted, result = refine_speech(events,choice,[[3000000,3500000]],{'purpose':'判断依据'}, {})
    assert adjusted == events and result == choice


def test_whole_second_terminal_rounding_is_never_automatic():
    from server.matching_events import speech_observations
    line = dict(start_ms=1000,end_ms=2000,text='原话',complete=True,
                requires=[],confidence='supported')
    audit = []
    result = speech_observations({'parts':[[line],[line]]},[(0,1890000),(1890000,3890000)],audit)
    first, second = result.events
    assert first.end_us == 1890000 and not first.complete and first.confidence == 'uncertain'
    assert second.complete and second.confidence == 'supported'
    assert audit == [dict(event_id='u1',reported_us=2000000,source_limit_us=1890000)]
    for end in (1499000,999999):
        with pytest.raises(ValueError):
            speech_observations({'parts':[[line]]},[(0,end)])
    with pytest.raises(ValueError):
        speech_observations({'parts':[[line | dict(end_ms=1891)]]},[(0,1890000)])


def test_word_alignment_respects_bounds_and_rejects_weak_evidence():
    from server.speech_timing import aligned_range
    text = "\u4eca\u5929\u5929\u6c14\u771f\u597d"
    events = {"u1": dict(description=text, start_us=0, end_us=2000000)}
    words = [dict(word=text, start=.05, end=1.95, conf=.94)]
    bounds = dict(start_us=0, end_us=2000000)
    assert aligned_range(events, ["u1"], words, bounds) == (0, 2000000)
    assert aligned_range(events, ["u1"], [words[0] | dict(conf=.2)], bounds) is None
    assert aligned_range(events, ["u1"], [], bounds) is None
    assert aligned_range(events, ["u1"], [words[0] | dict(start=8, end=9)], bounds) is None


@pytest.mark.parametrize("confidence", [.2, .95])
def test_matching_uses_word_times_or_flags_review(engine, monkeypatch, confidence):
    from core.scene import load_skills
    service, owner, pid, plan, asset, _, module = engine
    text = "\u4eca\u5929\u5929\u6c14\u771f\u597d"
    observation = dict(events=[event(kind="speech", description=text)], trace={},
                       speech_words=[dict(word=text, start=.25, end=1.15, conf=confidence)])
    monkeypatch.setattr(service.events, "observe", lambda *a: (observation, "fixture", True))
    monkeypatch.setattr(module, "model_path", lambda: "fixture")
    choice = dict(event_id="e1", preceding_ids=[], confidence="supported", evidence="fixture")
    monkeypatch.setattr(module, "call_model", lambda *a, **kw: (json.dumps(dict(candidates=[choice])), .1))
    result = service._analyze_pair(owner, pid, plan["storyboard_shots"][0], asset, load_skills()["talk"])
    clip, = result["candidates"]
    if confidence < .65:
        assert clip["confidence"] == "uncertain"
        assert result["trace"]["speech_review_required"] == [["e1"]]
    else:
        assert (clip["start_us"], clip["end_us"], clip["confidence"]) == (100000, 1300000, "supported")


def test_asr_keeps_full_source_when_provider_receives_windows(engine, monkeypatch):
    from types import SimpleNamespace
    from core.scene import load_skills
    service, owner, pid, _, asset, _, module = engine
    asset['source_range_json'] = json.dumps(dict(start_us=0, end_us=120000000))
    original = SimpleNamespace(has_audio=True)
    chunks = [SimpleNamespace(has_audio=True) for _ in range(3)]
    monkeypatch.setattr(module, 'probe_uploads', lambda uploads: [original])
    monkeypatch.setattr(module, 'speech_pauses', lambda source: [])
    windows = [(i*40000000, (i+1)*40000000) for i in range(3)]
    monkeypatch.setattr(module, 'speech_windows', lambda *args: windows)
    monkeypatch.setattr('core.analyzer.speech_sources', lambda *args: chunks)
    monkeypatch.setattr(module, 'model_path', lambda: 'fixture')
    seen = []
    monkeypatch.setattr(module, 'recognize', lambda source: seen.append(source) or [])
    def analyze(sources, *args, **kwargs):
        assert sources is chunks
        line = dict(start_ms=100, end_ms=2000, text='fixture', complete=True,
                    requires=[], confidence='supported')
        return json.dumps(dict(parts=[[line] for _ in sources]))
    monkeypatch.setattr(module, 'analyze', analyze)
    observed, _, _ = service.events.observe(owner, pid, asset, load_skills()['talk'])
    assert len(seen) == 1 and seen[0] is original
    assert observed['events'][-1]['start_us'] == 80100000


def test_word_timing_recovers_soft_onset_without_crossing_prior_word():
    from server.speech_timing import aligned_range
    text = "\u6625\u590f\u79cb\u51ac"
    events = {"a": dict(start_us=2000000, end_us=4000000, description=text)}
    bounds = dict(start_us=0, end_us=5000000)
    words = [dict(start=1.0, end=1.62, word="x", conf=.9),
             dict(start=2.2, end=3.8, word=text, conf=.9)]
    audit = {}
    assert aligned_range(events, ["a"], words, bounds, [(1300000,1700000)], audit)[0] == 1620000
    assert audit["review_reasons"] == []
    assert aligned_range(events, ["a"], words, bounds, [(500000,900000)])[0] == 2050000
    assert aligned_range(events, ["a"], words[:1], bounds, audit=audit) is None
    assert "coverage" in audit["review_reasons"]


def test_homophone_hint_cannot_promote_unsupported_timing(monkeypatch):
    import sys
    from types import SimpleNamespace
    from server.speech_timing import aligned_range
    monkeypatch.setitem(sys.modules, "pypinyin", SimpleNamespace(lazy_pinyin=lambda s: ["yi"] * len(s)))
    events = {"a": dict(start_us=0, end_us=2000000, description="\u4e00" * 4)}
    words = [dict(start=.25, end=1.75, word="\u8863" * 4, conf=.99)]
    audit = {}
    assert aligned_range(events, ["a"], words, dict(start_us=0, end_us=2000000), audit=audit) is None
    assert audit["unmatched_start"] == 4
    assert audit["phonetic_review"]["manual_range_us"] == [100000, 1900000]
    monkeypatch.setitem(sys.modules, "pypinyin", None)
    audit = {}
    assert aligned_range(events, ["a"], words, dict(start_us=0, end_us=2000000), audit=audit) is None
    assert audit["phonetic_status"] == "unavailable"


def test_pause_alignment_requires_matching_edges_and_word_gaps():
    from server.speech_chunks import supported_span
    events = {'a': dict(start_us=100000, end_us=1900000, description='abcdefghijk')}
    chunks = [dict(start_us=0, end_us=2000000, text='abcdefghijk')]
    words = [dict(start=.2, end=1.8, conf=.9)]
    assert supported_span(events, ['a'], chunks, words, {}) == (0, 2000000)
    assert supported_span(events, ['a'], chunks, words + [dict(start=1.9, end=2.1, conf=.9)], {}) is None
    assert supported_span(events, ['a'], chunks, [words[0] | dict(conf=.3)], {}) is None
    assert supported_span(events, ['a'], [chunks[0] | dict(text='xyabcdefghijk')], words, {}) is None
    assert supported_span(events, ['a'], chunks, [], {}) is None


def test_pause_alignment_preserves_short_tail_only_when_verified():
    from server.speech_chunks import supported_span
    events = {'a': dict(start_us=300000, end_us=3300000, description='abcdefghijk')}
    chunks = [dict(start_us=0, end_us=3000000, text='abcdefghijk'),
              dict(start_us=3000000, end_us=4500000, text='x')]
    words = [dict(start=1.1, end=2.8, conf=.9), dict(start=3.2, end=3.4, conf=.9)]
    pauses = [(0, 1000000), (3450000, 4000000)]
    audit = {}
    assert supported_span(events, ['a'], chunks, words, audit, pauses) == (300000, 3550000)
    assert audit['tail_word_preserved']
    for missing in (pauses[:1], pauses[1:]):
        assert supported_span(events, ['a'], chunks, words, {}, missing) is None
    extra = dict(start=3.45, end=3.6, conf=.95)
    assert supported_span(events, ['a'], chunks, words + [extra], {}, pauses) is None
    chunks[1]['text'] = 'extra words'
    assert supported_span(events, ['a'], chunks, words, {}, pauses) is None


@pytest.mark.parametrize('case', ['negation', 'digits', 'neighbor'])
def test_supported_words_cannot_change_meaning(engine, monkeypatch, case):
    from core.scene import load_skills
    service, owner, pid, plan, asset, _, module = engine
    target, spans = {
        'negation': ('\u4e0d\u5141\u8bb8\u76f4\u63a5\u5165\u6808', [
            ('\u5141\u8bb8', .48, .72), ('\u76f4\u63a5', .73, .93), ('\u5165\u6808', .94, 1.30)]),
        'digits': ('312\u4e0d\u80fd\u5165\u6808', [('\u4e0d\u80fd\u5165\u6808', .70, 1.40)]),
        'neighbor': ('\u4eca\u5929\u4ecb\u7ecd\u6808', [
            ('\u5927\u5bb6\u597d', .04, .55), ('\u4eca\u5929\u4ecb\u7ecd\u6808', .71, 1.40)])
    }[case]
    events = [event(kind='speech', description=target, start_us=700000 if case=='neighbor' else 0)]
    if case == 'neighbor':
        events.insert(0, event(kind='speech', event_id='prior', description=spans[0][0], end_us=600000))
    obs = dict(events=events, trace={}, speech_words=[dict(word=w,start=a,end=b,conf=.98) for w,a,b in spans])
    monkeypatch.setattr(service.events,'observe',lambda *a:(obs,'fixture',True))
    monkeypatch.setattr(module,'model_path',lambda:'fixture')
    choice = dict(event_id='e1', preceding_ids=[], confidence='supported', evidence='fixture')
    monkeypatch.setattr(module,'call_model',lambda *a,**kw:(json.dumps(dict(candidates=[choice])),.1))
    result = service._analyze_pair(owner,pid,plan['storyboard_shots'][0],asset,load_skills()['talk'])
    assert result['candidates'][0]['confidence'] == 'uncertain'
    assert result['trace']['speech_review_required'] == [['e1']]
    reason = 'neighbor_overlap' if case == 'neighbor' else 'critical_token_mismatch'
    assert reason in result['trace']['speech_alignment_metrics']['e1']['review_reasons']
