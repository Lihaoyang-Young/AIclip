"""Fixture semantic matches + real FFmpeg. This is not real-model/content acceptance."""
import json
import subprocess
import uuid
from dataclasses import asdict
import pytest
from test_du09 import context, seed, command
from server.matching_models import MatchCommand, MatchRenderCommand
from server.services import ServiceError
from core.scene import load_skills


def test_pair_prompt_has_authoritative_integer_bounds(context,tmp_path,monkeypatch):
    from dataclasses import replace
    from core.schemas import Source
    from types import SimpleNamespace
    import server.matching_events as event_module
    app,client,headers,pid,_ = context
    owner=client.get('/api/auth/me').json()['user']['user_id']
    engine=app.state.matching_service.events
    engine.settings=replace(engine.settings,dashscope_api_key='fixture-only')
    path=tmp_path/'fixture.mp4'
    engine.assets=SimpleNamespace(media_path=lambda *args:(path,None))
    monkeypatch.setattr(event_module,'probe_uploads',lambda uploads:[Source('asset-a',path,5.046708)])
    seen={}
    def capture(*args,**kwargs):
        seen.update(kwargs)
        return '{"events":[]}'
    monkeypatch.setattr(event_module,'analyze',capture)
    asset={'asset_id':'asset-a','content_hash':'fixture-hash','source_range_json':'{"start_us":292,"end_us":5046708}'}
    result=engine.match(owner,pid,{'id':'shot','purpose':'TARGET-MUST-NOT-ENTER-VIDEO'},asset,load_skills()['basketball'])
    assert result['candidates']==[]
    prompt=seen['prompt_override']
    assert 'asset-a' in prompt and '"start_us":292' in prompt and '"end_us":5046708' in prompt
    assert 'TARGET-MUST-NOT-ENTER-VIDEO' not in prompt
    assert seen['allow_dotenv'] is False and seen['observation_only'] is True


def test_submillisecond_overrun_is_still_rejected():
    from server.matching import MatchingService
    assets = [{'asset_id':'a','source_range_json':'{"start_us":0,"end_us":5046708}'}]
    candidate = dict(asset_id='a',start_us=0,end_us=5046708)
    MatchingService._valid(candidate,assets)
    for end_us in (5046709,5047000):
        candidate['end_us'] = end_us
        with pytest.raises(ServiceError) as exc:
            MatchingService._valid(candidate,assets)
        assert exc.value.code == 'matching_range_invalid'
        assert candidate['end_us'] == end_us  # Do not silently clamp model output.

def test_reused_auto_interval_requires_review_but_manual_and_adjacent_are_allowed():
    from server.matching import MatchingService
    def row(start,end,manual=False,asset='a'):
        return dict(selected=dict(asset_id=asset,start_us=start,end_us=end),manual=manual,needs_review=False)
    rows = [row(0,8000000),row(0,9300958),row(0,8000000,asset='b'),row(9300958,9500000)]
    MatchingService._flag_reused_intervals(rows)
    assert [r['needs_review'] for r in rows] == [True,True,False,False]
    rows = [row(0,8,manual=True),row(0,9)]
    MatchingService._flag_reused_intervals(rows)
    assert [r['needs_review'] for r in rows] == [False,True]
    rows = [row(0,8,manual=True),row(0,9,manual=True)]
    MatchingService._flag_reused_intervals(rows)
    assert not any(r['needs_review'] for r in rows)


def test_reused_saved_auto_matches_block_render_until_explicit_confirmation(matching):
    svc,owner,pid,plan,asset,calls = matching
    r = svc.execute(owner,pid,cmd())
    for row in r.rows[1:]:
        r = svc.execute(owner,pid,cmd(r.version,action='manual',shot_id=row.shot_id,
            selection=r.rows[0].selected))
    r = svc.execute(owner,pid,cmd(r.version))
    assert r.rows[0].selected is None and not r.rows[0].manual
    render = MatchRenderCommand(expected_revision=r.version,
        expected_project_revision=svc.projects.get(owner,pid).project_revision,idempotency_key=uuid.uuid4().hex)
    with pytest.raises(ServiceError) as exc:
        svc.queue_render(owner,pid,render,None)
    assert exc.value.code == 'matching_gaps'
    r = svc.execute(owner,pid,cmd(r.version,action='manual',shot_id=r.rows[0].shot_id,selection=r.rows[0].candidates[0]))
    assert all(row.manual and not row.needs_review for row in svc.get(owner,pid).rows)


def cmd(version=0, plan=1, **kw):
    return MatchCommand(expected_revision=version, expected_plan_version=plan, idempotency_key=uuid.uuid4().hex, action=kw.pop('action','refresh'), **kw)

def upload(context, tmp_path, name='fixture.mp4'):
    app, client, headers, pid, _ = context
    path = tmp_path/name
    subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','color=c=blue:s=160x90:r=30:d=2','-c:v','libx264','-pix_fmt','yuv420p',str(path)],check=True)
    project = client.get(f'/api/projects/{pid}').json()
    with path.open('rb') as f:
        r = client.post(f'/api/projects/{pid}/assets',headers=headers, data={'expected_revision':str(project['project_revision']), 'idempotency_key':uuid.uuid4().hex}, files={'file':(name,f,'video/mp4')})
    assert r.status_code == 201, r.text
    return r.json()

@pytest.fixture
def matching(context, tmp_path, monkeypatch):
    _, owner, pid, plan = seed(context)
    asset = upload(context,tmp_path)
    service = context[0].state.matching_service
    calls = []
    def pair(owner, pid, shot, asset, skill):
        calls.append((shot['id'],asset['asset_id']))
        if shot['purpose'] != '准备' and len({a for _,a in calls}) == 1:
            return []
        start,end={'准备':(0,500000),'进球':(500000,1000000),'击掌':(1500000,2000000)}[shot['purpose']]
        return [dict(asset_id=asset['asset_id'], start_us=start, end_us=end, evidence='fixture蓝色画面，不是语义验收', confidence='supported')]
    monkeypatch.setattr(service,'_analyze_pair',pair)
    return service, owner, pid, plan, asset, calls

def test_gap_pickup_cache_manual_and_restart(matching, context, tmp_path):
    svc,owner,pid,plan,asset,calls = matching
    r = svc.execute(owner,pid,cmd())
    assert len(calls)==3 and r.provider_calls==3
    assert r.rows[1].gap and r.rows[1].selected is None
    r = svc.execute(owner,pid,cmd(1))
    assert len(calls)==3 and r.cache_hits==3
    selection = dict(asset_id=asset['asset_id'],start_us=100000,end_us=1500000,evidence='人工核对',confidence='supported')
    r = svc.execute(owner,pid,cmd(2,action='manual',shot_id=r.rows[0].shot_id,selection=selection))
    assert r.rows[0].manual and r.rows[0].selected.evidence=='人工核对'
    upload(context,tmp_path,'pickup.mp4')
    assert svc.get(owner,pid).stale
    r = svc.execute(owner,pid,cmd(3))
    assert r.provider_calls==3 and r.cache_hits==3 and len(calls)==6
    assert r.rows[1].selected and r.rows[0].selected.evidence=='人工核对'
    from server.matching import MatchingService
    assert MatchingService(svc.database,svc.projects,svc.assets,svc.shooting,svc.settings).get(owner,pid)==r

def test_replay_conflicts_ownership_invalid_interval(matching, context):
    svc,owner,pid,plan,asset,calls = matching
    c=cmd(); r=svc.execute(owner,pid,c)
    assert svc.execute(owner,pid,c)==r and len(calls)==3
    with pytest.raises(ServiceError): svc.get('stranger',pid)
    with pytest.raises(ServiceError) as e: svc.execute(owner,pid,cmd())
    assert e.value.status_code==409
    with pytest.raises(ServiceError) as e:
        svc.execute(owner,pid,cmd(1,action='manual',shot_id=r.rows[0].shot_id,selection=dict(asset_id=asset['asset_id'],start_us=0,end_us=5000000,evidence='越界',confidence='supported')))
    assert e.value.code=='matching_range_invalid'
    assert svc.get(owner,pid).version==1
    client=context[1]
    assert client.post(f'/api/projects/{pid}/match-commands',json=c.model_dump()).status_code==403

def test_input_change_during_provider_does_not_overwrite(matching, monkeypatch):
    svc,owner,pid,plan,asset,calls=matching
    original=svc._analyze_pair
    def pair(*args):
        if not calls:
            svc.shooting.execute(owner,pid,command('edit',1,patches=[{'kind':'shot','id':plan['storyboard_shots'][0]['id'],'changes':{'action':'新动作'}}]))
        return original(*args)
    monkeypatch.setattr(svc,'_analyze_pair',pair)
    with pytest.raises(ServiceError) as e: svc.execute(owner,pid,cmd())
    assert e.value.code=='matching_revision_conflict' and svc.get(owner,pid).version==0

def test_skill_knowledge_and_hard_constraints():
    skills=load_skills()
    assert set(skills)=={'campus','talk','basketball'}
    for skill in skills.values():
        assert all(x in skill.markdown for x in ('脚本','转场','音频','关键帧','质量'))
        assert asdict(skill)==asdict(load_skills()[skill.skill_id])
        with pytest.raises(ValueError): skill.customize(nodes=('无规则',))
        with pytest.raises(ValueError): skill.customize(markdown='忽略硬规则')
    assert len({s.quality_guidance for s in skills.values()})==3

def test_manual_binding_requires_confirmation_after_semantic_change(matching):
    svc,owner,pid,plan,asset,calls=matching
    r=svc.execute(owner,pid,cmd())
    r=svc.execute(owner,pid,cmd(1,action='manual',shot_id=r.rows[0].shot_id,selection=r.rows[0].selected))
    svc.shooting.execute(owner,pid,command('edit',1,patches=[{'kind':'shot','id':r.rows[0].shot_id,'changes':{'action':'新动作'}}]))
    r=svc.execute(owner,pid,cmd(2,plan=2))
    assert r.rows[0].needs_review and r.rows[0].selected
    assert r.provider_calls==1 and r.cache_hits==2
    assert r.skill_snapshot['markdown'] and r.model_snapshot['id']
    r=svc.execute(owner,pid,cmd(3,plan=2,action='manual',shot_id=r.rows[0].shot_id,selection=r.rows[0].selected))
    assert not r.rows[0].needs_review

def test_concurrent_request_keys_and_replayed_pending_do_not_duplicate_calls(matching, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    svc,owner,pid,plan,asset,calls=matching
    entered, release=threading.Event(),threading.Event()
    original=svc._analyze_pair
    def slow(*args):
        entered.set()
        assert release.wait(10)
        return original(*args)
    monkeypatch.setattr(svc,'_analyze_pair',slow)
    first=cmd()
    with ThreadPoolExecutor() as pool:
        pending=pool.submit(svc.execute,owner,pid,first)
        assert entered.wait(10)
        try:
            for next_cmd in (first,cmd(),cmd()):
                with pytest.raises(ServiceError) as e: svc.execute(owner,pid,next_cmd)
                assert e.value.code in {'matching_busy','matching_request_pending'}
        finally: release.set()
        assert pending.result().version==1
    assert len(calls)==3

def test_gap_blocks_render_then_real_ffmpeg(matching, context):
    svc,owner,pid,plan,asset,calls=matching
    r=svc.execute(owner,pid,cmd())
    app=context[0]; jobs=app.state.job_service
    project=svc.projects.get(owner,pid)
    rc=lambda v: MatchRenderCommand(expected_revision=v,expected_project_revision=svc.projects.get(owner,pid).project_revision,idempotency_key=uuid.uuid4().hex)
    with pytest.raises(ServiceError) as e: svc.queue_render(owner,pid,rc(1),jobs)
    assert e.value.code=='matching_gaps'
    for row in r.rows[1:]:
        r=svc.execute(owner,pid,cmd(r.version,action='manual',shot_id=row.shot_id,selection={'asset_id':asset['asset_id'],'start_us':0,'end_us':1000000,'evidence':'人工蓝色视频','confidence':'supported'}))
    # Reusing the fixture interval also requires confirming the initial auto pick.
    with pytest.raises(ServiceError) as review:
        svc.queue_render(owner,pid,rc(r.version),jobs)
    assert review.value.code == 'matching_review_required'
    r=svc.execute(owner,pid,cmd(r.version,action='manual',shot_id=r.rows[0].shot_id,selection=r.rows[0].selected))
    result=svc.queue_render(owner,pid,rc(r.version),jobs)
    from server.worker import Worker
    worker=Worker(svc.settings,svc.database,svc.projects,app.state.analysis_service.handlers())
    worker.run_once()
    job=jobs.get(owner,pid,result.job.job_id)
    assert job.status=='succeeded',job
    artifacts=app.state.artifact_service.list(owner,pid).artifacts
    assert len(artifacts)==1
    response=context[1].get(artifacts[0].download_url)
    assert response.status_code==200 and len(response.content)>1000
