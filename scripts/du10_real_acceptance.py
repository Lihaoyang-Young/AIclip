"""Real DU10 matching/export from human annotated footage; never substitutes fixtures.

Input JSON: {skill_id, goal, assets:[{id,path}], units:[{id,asset_id,start_us,end_us,requires:[]}]}
Units are human-labelled complete sentences/actions; dependencies name earlier units.
Keep this private input and resulting raw model responses under ignored outputs/.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
from typing import Literal
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pydantic import Field, StrictInt, model_validator
from server.shooting_models import StrictModel

def monitored_request(stage, request, write, interval=30):
    """Record local liveness, without changing or retrying a provider request."""
    import threading
    import time
    start = time.monotonic()
    done = threading.Event()

    def report(state):
        elapsed = int(time.monotonic()-start)
        write('request-progress.json', dict(stage=stage, state=state,
              elapsed_s=elapsed, updated_unix_s=int(time.time())))
        print(f'DU10 {stage} {state} {elapsed}s', flush=True)

    def heartbeat():
        while not done.wait(interval):
            report('waiting')

    report('waiting')
    worker = threading.Thread(target=heartbeat, daemon=True)
    worker.start()
    try:
        return request()
    finally:
        done.set()
        worker.join()
        report('finished')


class InputAsset(StrictModel):
    id: str = Field(min_length=1)
    path: str = Field(min_length=1)

class Unit(StrictModel):
    id: str = Field(min_length=1)
    asset_id: str
    start_us: StrictInt = Field(ge=0)
    end_us: StrictInt = Field(gt=0)
    requires: list[str] = Field(default_factory=list)
    required: bool = True
    sequence: StrictInt | None = Field(default=None, gt=0)

class Manifest(StrictModel):
    skill_id: Literal['campus','talk','basketball']
    goal: str = Field(min_length=1, max_length=8000)
    assets: list[InputAsset] = Field(min_length=1)
    units: list[Unit] = Field(min_length=1)
    duration_range_us: tuple[StrictInt, StrictInt] | None = None
    pickup_asset_ids: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def references(self):
        if self.duration_range_us is not None:
            low, high = self.duration_range_us
            if not 0 < low <= high:
                raise ValueError('目标时长范围无效')
        aids = {a.id for a in self.assets}
        if len(set(self.pickup_asset_ids)) != len(self.pickup_asset_ids) or not set(self.pickup_asset_ids) < aids:
            raise ValueError('补拍ID须唯一且必须保留初始素材')
        ids = {u.id for u in self.units}
        if len(aids) != len(self.assets) or len(ids) != len(self.units):
            raise ValueError('素材和标注ID必须唯一')
        for u in self.units:
            if u.asset_id not in aids or u.start_us >= u.end_us or not set(u.requires) <= ids - {u.id}:
                raise ValueError('标注区间或依赖无效')
        graph = {u.id:u.requires for u in self.units}
        visiting, done = set(), set()
        def visit(node):
            if node in visiting: raise ValueError('标注依赖不能成环')
            if node in done: return
            visiting.add(node)
            for dep in graph[node]: visit(dep)
            visiting.remove(node); done.add(node)
        for node in graph: visit(node)
        return self

def continuous_selections(selections):
    """Adjacent same-source clips with no source-time gap play continuously."""
    merged = []
    for clip in selections:
        if merged and merged[-1]['asset_id'] == clip['asset_id'] and merged[-1]['end_us'] == clip['start_us']:
            merged[-1]['end_us'] = clip['end_us']
        else:
            merged.append(dict(clip))
    return merged

def check_units(units, selections, bindings):
    """No clip may intersect only part of a labelled unit; dependencies precede it."""
    positions = {}
    selections = continuous_selections(selections)
    for u in units:
        aid = bindings[u.asset_id]
        for i, c in enumerate(selections):
            if c['asset_id'] != aid:
                continue
            overlaps = c['start_us'] < u.end_us and u.start_us < c['end_us']
            if overlaps and not (c['start_us'] <= u.start_us and c['end_us'] >= u.end_us):
                raise ValueError(f'句子/动作被切断：{u.id}')
            if overlaps and u.sequence is not None and u.id in positions:
                raise ValueError(f'标注单元重复：{u.id}')
            if overlaps: positions.setdefault(u.id, (i, u.start_us))
    if any(u.required and u.id not in positions for u in units):
        raise ValueError('成片遗漏必须保留的标注单元')
    if not positions:
        raise ValueError('成片未覆盖任何人工标注单元')
    for u in units:
        if u.id in positions and any(dep not in positions or positions[dep] >= positions[u.id] for dep in u.requires):
            raise ValueError(f'语义/动作依赖缺失或倒置：{u.id}')
    ordered = sorted((u for u in units if u.sequence is not None and u.id in positions),
                     key=lambda u: u.sequence)
    for left, right in zip(ordered, ordered[1:]):
        a, b = positions[left.id], positions[right.id]
        if a >= b:
            raise ValueError(f'标注顺序倒置：{right.id}')
        if left.asset_id == right.asset_id and left.end_us == right.start_us and a[0] != b[0]:
            raise ValueError(f'连续动作或语句被打断：{right.id}')
    return positions

def check_duration(manifest, selections):
    duration = sum(c['end_us'] - c['start_us'] for c in selections)
    if manifest.duration_range_us is not None:
        low, high = manifest.duration_range_us
        if not low <= duration <= high:
            raise ValueError('成片区间总时长不在预先登记的范围内')
    return duration

def check_pickup(before, after, original_assets, final_assets, pickup_count):
    old_gaps = sum(r['required'] and r['selected'] is None for r in before['rows'])
    new_gaps = sum(r['required'] and r['selected'] is None for r in after['rows'])
    if old_gaps < 1 or new_gaps >= old_gaps:
        raise ValueError('补拍未减少预先要求的必拍缺口')
    old = {a['asset_id']:a['content_hash'] for a in original_assets}
    final = {a['asset_id']:a['content_hash'] for a in final_assets}
    if any(final.get(aid) != value for aid,value in old.items()):
        raise ValueError('追加补拍改变了原素材ID或哈希')
    expected_hits = len(before['rows']) * len(original_assets)
    expected_calls = len(before['rows']) * pickup_count
    expected_video = pickup_count if 'video_provider_calls' in after else 0
    if 'video_provider_calls' in after:
        new_ids=set(final)-set(old)
        traces=after.get('analysis_traces',[])
        new_traces=[t for t in traces if t['asset_id'] in new_ids]
        if (len(new_traces)!=expected_calls or any(t.get('pair_cache_hit') for t in new_traces)
            or len({(t['asset_id'],t['shot_id']) for t in new_traces})!=expected_calls
            or sum(t.get('video_provider_calls',0) for t in new_traces)!=pickup_count
            or sum(t.get('pair_cache_hit',False) for t in traces if t['asset_id'] in old)!=expected_hits):
            raise ValueError('补拍分析轨迹与缓存不一致')
        expected_calls=sum(int(t.get('observed_events',0)>0) for t in new_traces)
    if (after['cache_hits'] != expected_hits or after['provider_calls'] != expected_calls + expected_video
        or after.get('video_provider_calls',0) != expected_video
        or after.get('pair_provider_calls',expected_calls) != expected_calls):
        raise ValueError('补拍未按素材分镜复用分析缓存')
    return {'initial_required_gaps':old_gaps,'final_required_gaps':new_gaps,
            'original_assets_unchanged':True,'cache_hits':after['cache_hits'],
            'provider_calls':after['provider_calls'], 'video_provider_calls':after.get('video_provider_calls',0),
            'pair_provider_calls':after.get('pair_provider_calls',after['provider_calls'])}

def diagnose_selection(manifest, selections, bindings):
    """Offline diagnostics only: never repair selections using reference labels."""
    clips = continuous_selections(selections)
    cut_units, missing_units, overlaps = [], [], []
    for unit in manifest.units:
        related = [c for c in clips if c['asset_id'] == bindings[unit.asset_id]
                   and c['start_us'] < unit.end_us and unit.start_us < c['end_us']]
        if any(not (c['start_us'] <= unit.start_us and c['end_us'] >= unit.end_us) for c in related):
            cut_units.append(unit.id)
        if unit.required and not any(c['start_us'] <= unit.start_us and c['end_us'] >= unit.end_us for c in related):
            missing_units.append(unit.id)
    for i, a in enumerate(selections):
        for j, b in enumerate(selections[i+1:], i+1):
            if a['asset_id'] == b['asset_id'] and max(a['start_us'],b['start_us']) < min(a['end_us'],b['end_us']):
                overlaps.append([i,j])
    errors = []
    for check in (lambda:check_units(manifest.units,selections,bindings), lambda:check_duration(manifest,selections)):
        try: check()
        except ValueError as exc: errors.append(str(exc))
    required_us = sum(u.end_us-u.start_us for u in manifest.units if u.required)
    selected_us = sum(c['end_us']-c['start_us'] for c in selections)
    upper = manifest.duration_range_us[1] if manifest.duration_range_us else None
    return {'annotation_pass':not errors, 'gate_errors':errors, 'cut_units':cut_units,
            'selected_duration_us':selected_us, 'required_units_total_us':required_us,
            'remaining_after_required_us':upper-required_us if upper is not None else None,
            'missing_required_units':missing_units, 'overlapping_selection_indices':overlaps,
            'selected_intervals':[{k:c[k] for k in ('asset_id','start_us','end_us')} for c in selections],
            'real_provider_retried':False}


def provider_failure_info(error):
    """Only exception classes and upstream status, never URLs, response or key."""
    from urllib.error import HTTPError, URLError
    info = {'provider_error': error.code, 'cause_types': []}
    cause = error.__cause__
    while cause is not None and len(info['cause_types']) < 6:
        info['cause_types'].append(type(cause).__name__)
        if isinstance(cause, HTTPError):
            info['upstream_http_status'] = cause.code
        if isinstance(cause, URLError) and isinstance(cause.reason, BaseException):
            info['cause_types'].append(type(cause.reason).__name__)
            break
        cause = cause.__cause__
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest', type=Path)
    p.add_argument('--env-file', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--inspect-run', type=Path, help='Read frozen evidence and diagnose locally; no model calls')
    a = p.parse_args()
    if a.inspect_run:
        if a.manifest or a.output or a.env_file:
            p.error('--inspect-run cannot be combined with live acceptance arguments')
        read = lambda name:json.loads((a.inspect_run/name).read_text(encoding='utf-8'))
        manifest = Manifest.model_validate(read('manifest-snapshot.json'))
        selected = [r['selected'] for r in read('matches.json')['rows'] if r['selected']]
        report = diagnose_selection(manifest,selected,read('bindings.json'))
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return 0 if report['annotation_pass'] else 1
    if a.manifest is None or a.output is None:
        p.error('--manifest and --output are required for real acceptance')
    manifest = Manifest.model_validate_json(a.manifest.read_text(encoding='utf-8'))
    paths = {x.id:(a.manifest.parent/x.path).resolve() for x in manifest.assets}
    if any(not x.is_file() for x in paths.values()): p.error('标注素材文件缺失；未调用模型')
    if a.env_file:
        from core.analyzer import _read_env_file
        for key,value in _read_env_file(a.env_file).items():
            if key in {'DASHSCOPE_API_KEY','AICLIP_MODEL','AICLIP_API_URL','AICLIP_TIMEOUT_S'}: os.environ[key]=value
    if not os.environ.get('DASHSCOPE_API_KEY'): p.error('未配置真实Provider；未调用模型')
    from urllib.parse import urlsplit
    from server.config import Settings
    settings = Settings.from_env()
    endpoint = urlsplit(settings.analysis_api_url)
    if endpoint.scheme != 'https' or endpoint.hostname != 'dashscope.aliyuncs.com':
        p.error('正式验收只允许真实DashScope HTTPS地址；拒绝本地fixture，未调用模型')
    os.environ['AICLIP_PROVIDER_ALLOW_LOOPBACK'] = '0'

    out = a.output.resolve()
    if out.exists() and any(out.iterdir()): p.error('输出目录已有证据，请使用新的空目录；不会重复调用模型')
    out.mkdir(parents=True,exist_ok=True)
    def write(name,value): (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    write('manifest-snapshot.json',manifest.model_dump())
    write('input-hashes.json',{key:hashlib.sha256(path.read_bytes()).hexdigest() for key,path in paths.items()})
    from fastapi.testclient import TestClient
    from server.app import create_app, CSRF_COOKIE
    from server.worker import Worker
    app = create_app(data_dir=out/'private-data', secure_cookies=False)
    result = {'provider':'real','status':'running','human_content_review':'pending',
              'model':settings.analysis_model,'model_revision':settings.analysis_model_revision}
    write('result.json',result)
    from server.services import ServiceError
    original_handler = app.exception_handlers[ServiceError]

    @app.exception_handler(ServiceError)
    def record_failure(request, exc):
        if exc.status_code == 502:
            result.update(provider_failure_info(exc))
        return original_handler(request, exc)

    stage = 'register'
    try:
        with TestClient(app) as c:
            r=c.post('/api/auth/register',headers={'Origin':'http://testserver'},json={'username':'du10-'+uuid.uuid4().hex[:12],'password':uuid.uuid4().hex}); r.raise_for_status()
            headers={'X-CSRF-Token':c.cookies[CSRF_COOKIE]}
            def post(path,body):
                def send():
                    r = c.post(path, headers=headers, json=body)
                    r.raise_for_status()
                    return r.json()
                if stage in ('planning', 'matching', 'pickup', 'render'):
                    return monitored_request(stage, send, write)
                return send()
            project=post('/api/projects',{'name':'DU10 实片验证','start_mode':'idea'})
            base='/api/projects/'+project['project_id']
            result['project_id'] = project['project_id']
            stage = 'planning'
            planning=post(base+'/plan-commands',{'action':'generate','goal':manifest.goal,'expected_revision':0,'idempotency_key':uuid.uuid4().hex})
            write('planning.json', planning)
            bindings={}
            stage = 'upload'
            def upload(assets):
                for x in assets:
                    project=c.get(base).json()
                    with paths[x.id].open('rb') as f:
                        r=c.post(base+'/assets',headers=headers,data={'expected_revision':str(project['project_revision']),'idempotency_key':uuid.uuid4().hex},files={'file':(paths[x.id].name,f,'video/mp4')})
                    r.raise_for_status(); bindings[x.id]=r.json()['asset_id']
            upload([x for x in manifest.assets if x.id not in manifest.pickup_asset_ids])
            write('bindings.json',bindings)
            stage = 'matching'
            matches=post(base+'/match-commands',{'action':'refresh','expected_revision':0,'expected_plan_version':planning['current_revision'],'skill_id':manifest.skill_id,'idempotency_key':uuid.uuid4().hex})
            if manifest.pickup_asset_ids:
                write('matches-before-pickup.json',matches)
                original_assets=c.get(base+'/assets').json()['assets']
                write('assets-before-pickup.json',original_assets)
                stage = 'pickup'
                upload([x for x in manifest.assets if x.id in manifest.pickup_asset_ids])
                after=post(base+'/match-commands',{'action':'refresh','expected_revision':matches['version'],'expected_plan_version':planning['current_revision'],'skill_id':manifest.skill_id,'idempotency_key':uuid.uuid4().hex})
                write('matches.json',after); write('bindings.json',bindings)
                final_assets=c.get(base+'/assets').json()['assets']
                write('assets-after-pickup.json',final_assets)
                stage = 'pickup_check'
                write('pickup-check.json',check_pickup(matches,after,original_assets,final_assets,len(manifest.pickup_asset_ids)))
                matches=after
            write('matches.json',matches); write('bindings.json',bindings)
            selected=[r['selected'] for r in matches['rows'] if r['selected']]
            stage = 'annotation_check'
            diagnostics = diagnose_selection(manifest,selected,bindings)
            write('annotation-diagnostics.json',diagnostics)
            if not diagnostics['annotation_pass']:
                names = {v:k for k,v in bindings.items()}
                chosen = [names.get(c['asset_id'], '?') for c in selected]
                seconds = sum(c['end_us']-c['start_us'] for c in selected)/1e6
                print(f"已选 {chosen}，共 {seconds:.3f} 秒，缺失 {diagnostics['missing_required_units']}，"
                      f"截断 {diagnostics['cut_units']}，原因 {diagnostics['gate_errors']}")
            gaps = [row for row in matches['rows'] if row['required'] and not row['selected']]
            if gaps:
                stage = 'matching_gaps'
                candidates = [c for row in gaps for c in row['candidates']]
                supported = sum(c['confidence'] == 'supported' for c in candidates)
                raise ValueError(f'必选分镜未匹配 {len(gaps)} 个，缺口候选 {len(candidates)} 个，支持 {supported} 个；请查看 matches.json')
            positions=check_units(manifest.units,selected,bindings)
            duration = check_duration(manifest, selected)
            write('annotation-check.json',{'covered_units':positions,'total_units':len(manifest.units),'selected_duration_us':duration,'duration_range_us':manifest.duration_range_us})
            project=c.get(base).json()
            stage = 'render'
            queued=post(base+'/match-render',{'expected_revision':matches['version'],'expected_project_revision':project['project_revision'],'idempotency_key':uuid.uuid4().hex})
            worker=Worker(app.state.settings,app.state.database,app.state.project_service,app.state.analysis_service.handlers())
            worker.run_once()
            job=c.get(base+'/jobs/'+queued['job']['job_id']).json(); write('job.json',job)
            if job['status']!='succeeded': raise ValueError('真实导出任务未成功')
            artifacts=c.get(base+'/artifacts').json()['artifacts']
            media=c.get(artifacts[0]['download_url']); media.raise_for_status(); (out/'output.mp4').write_bytes(media.content)
            write('artifacts.json',artifacts)
            result.update(status='technical_pass_human_pending',project_id=project['project_id'])
    except Exception as exc:
        result.update(status='failed',error_type=type(exc).__name__,stage=stage)
        # Persist only local gate errors or the HTTP status, never provider bodies/keys.
        if isinstance(exc, ValueError): result['gate_error'] = str(exc)
        if getattr(exc, 'response', None) is not None:
            result['http_status'] = exc.response.status_code
            if exc.response.status_code == 502:
                try:
                    body = exc.response.json()
                except ValueError:
                    body = {}
                if isinstance(body, dict) and body.get('code') == 'matching_stream_incomplete':
                    result['provider_error'] = 'matching_stream_incomplete'
                    result['gate_error'] = '模型响应传输不完整，未使用残缺内容，未自动重试；请先核对调用记录'
        write('result.json',result)
        if 'cause_types' in result:
            print('Provider:', result['provider_error'], result['cause_types'],
                  'upstream HTTP:', result.get('upstream_http_status', 'n/a'))
        print(f"FAILED stage={stage}; " + (result.get('gate_error') or f"HTTP status={result.get('http_status', 'n/a')}; see private provider records")); return 1
    write('result.json',result); print(json.dumps(result)); return 0

if __name__=='__main__': raise SystemExit(main())
