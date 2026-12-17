"""DU-09 HTTP/domain regression. Fixture providers are NOT real-model acceptance."""
from __future__ import annotations

import copy
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from server.app import create_app, CSRF_COOKIE
from server.config import Settings
from server.database import Database
from server.services import ServiceError, ProjectService
from server.shooting import ShootingService, digest
from server.shooting_models import PlanCommand, ShootingPlan


def sample():
    return {
        'version': 1, 'goal': '校园篮球赛', 'narrative': '准备、比赛、终场击掌',
        'script': [{'id': f'b{i}', 'text': text, 'shot_ids': [f's{i}']} for i, text in enumerate(['介绍比赛', '记录进球', '终场击掌'], 1)],
        'storyboard_shots': [{'id': f's{i}', 'purpose': text, 'action': text, 'dialogue': '', 'framing': '中景', 'camera_position': '场边平视', 'movement': '固定', 'required': i < 3, 'status': 'planned'} for i, text in enumerate(['准备', '进球', '击掌'], 1)],
        'checklist': [{'id': f'c{i}', 'shot_id': f's{i}', 'text': text, 'notes': '', 'completed': False} for i, text in enumerate(['拍场地', '拍进球', '拍击掌'], 1)],
    }


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.delenv('DASHSCOPE_API_KEY', raising=False)
    app = create_app(data_dir=tmp_path, secure_cookies=False)
    with TestClient(app) as client:
        response = client.post('/api/auth/register', headers={'Origin': 'http://testserver'}, json={'username': 'du09-owner', 'password': 'aiclip-test-password-2026'})
        assert response.status_code == 201
        headers = {'X-CSRF-Token': client.cookies[CSRF_COOKIE]}
        project = client.post('/api/projects', headers=headers, json={'name': '拍摄计划', 'start_mode': 'idea'}).json()
        service = app.state.shooting_service
        calls = []
        def provider(task):
            calls.append(copy.deepcopy(task))
            return sample(), {'model': 'fixture-only'}
        monkeypatch.setattr(service, '_model', provider)
        yield app, client, headers, project['project_id'], calls


def command(action, revision=0, **kwargs):
    import uuid
    return PlanCommand(action=action, expected_revision=revision, idempotency_key=uuid.uuid4().hex, **kwargs)


def seed(context):
    app, client, headers, pid, _ = context
    cmd = command('generate', goal='校园篮球赛，记录进球和终场')
    response = client.post(f'/api/projects/{pid}/plan-commands', headers=headers, json=cmd.model_dump())
    assert response.status_code == 200, response.text
    owner = client.get('/api/auth/me').json()['user']['user_id']
    return app.state.shooting_service, owner, pid, response.json()['plan']


def test_idea_skip_clarification_and_http_persistence(context):
    app, client, headers, pid, calls = context
    empty = client.get(f'/api/projects/{pid}/plans').json()
    assert empty['current_revision'] == 0 and empty['plan'] is None and len(empty['questions']) == 3
    service, owner, pid, plan = seed(context)
    assert calls[0]['clarification'] == ''
    assert plan['version'] == 1 and len(plan['script']) == 3
    assert all(s['id'].startswith('shot_') for s in plan['storyboard_shots'])
    assert client.get(f'/api/projects/{pid}/plans').json()['plan'] == plan
    import json
    with service.database.read() as c:
        state = json.loads(c.execute('SELECT state_json FROM projects WHERE project_id=?', (pid,)).fetchone()[0])
    assert state['shooting_plan_ref']['revision'] == 1


def test_script_shot_checklist_are_independently_editable(context):
    service, owner, pid, p = seed(context)
    patches = [
        {'kind': 'plan', 'id': 'plan', 'changes': {'narrative': '新叙事'}},
        {'kind': 'script', 'id': p['script'][0]['id'], 'changes': {'text': '手改开场'}},
        {'kind': 'shot', 'id': p['storyboard_shots'][1]['id'], 'changes': {'framing': '近景'}},
        {'kind': 'checklist', 'id': p['checklist'][0]['id'], 'changes': {'notes': '携带三脚架'}},
    ]
    result = service.execute(owner, pid, command('edit', 1, patches=patches)).plan
    assert result.narrative == '新叙事'
    assert result.script[0].text == '手改开场' and result.storyboard_shots[1].framing == '近景'
    assert result.checklist[0].notes == '携带三脚架'
    assert result.script[1].model_dump() == p['script'][1]
    assert result.checklist[1].model_dump() == p['checklist'][1]


@pytest.mark.parametrize('via', ['shot', 'checklist'])
def test_progress_linkage_and_restart(context, via):
    service, owner, pid, p = seed(context)
    target = {'kind': via, 'id': p['storyboard_shots'][1]['id'] if via == 'shot' else p['checklist'][1]['id'], 'changes': {'status': 'filmed'} if via == 'shot' else {'completed': True}}
    result = service.execute(owner, pid, command('edit', 1, patches=[target]))
    assert result.progress['filmed'] == 1 and result.progress['required_filmed'] == 1
    assert result.plan.storyboard_shots[1].status == 'filmed' and result.plan.checklist[1].completed is True
    settings = service.settings
    db = Database(settings)
    reopened = ShootingService(db, ProjectService(db), settings)
    assert reopened.get(owner, pid) == service.get(owner, pid)


def test_conflicting_progress_rolls_back(context):
    service, owner, pid, p = seed(context)
    with pytest.raises(ServiceError, match='互相矛盾') as e:
        service.execute(owner, pid, command('edit', 1, patches=[
            {'kind': 'shot', 'id': p['storyboard_shots'][0]['id'], 'changes': {'status': 'skipped'}},
            {'kind': 'checklist', 'id': p['checklist'][0]['id'], 'changes': {'completed': True}},
        ]))
    assert e.value.status_code == 422
    assert service.get(owner, pid).plan.model_dump() == p


def test_multi_checklist_partial_undo_and_skip_contract(context, monkeypatch):
    service = context[0].state.shooting_service
    multi = sample()
    multi['checklist'].append({'id': 'c1_extra', 'shot_id': 's1', 'text': '补拍特写', 'notes': '', 'completed': False})
    monkeypatch.setattr(service, '_model', lambda task: (multi, {'model': 'fixture-only'}))
    service, owner, pid, plan = seed(context)
    shot_id = plan['storyboard_shots'][0]['id']
    checks = [item['id'] for item in plan['checklist'] if item['shot_id'] == shot_id]
    assert len(checks) == 2

    def save(patches, status, completed):
        revision = service.get(owner, pid).current_revision
        result = service.execute(owner, pid, command('edit', revision, patches=patches))
        assert result.plan.storyboard_shots[0].status == status
        assert [item.completed for item in result.plan.checklist if item.shot_id == shot_id] == completed
        assert result.progress['filmed'] == (1 if status == 'filmed' else 0)
        reopened = ShootingService(Database(service.settings), ProjectService(service.database), service.settings)
        assert reopened.get(owner, pid).model_dump() == result.model_dump(exclude={'replayed'})
        return result

    shot = lambda status: {'kind': 'shot', 'id': shot_id, 'changes': {'status': status}}
    check = lambda i, done: {'kind': 'checklist', 'id': checks[i], 'changes': {'completed': done}}
    save([check(0, True)], 'planned', [True, False])
    save([check(1, True)], 'filmed', [True, True])
    save([check(0, False)], 'planned', [False, True])
    save([shot('filmed')], 'filmed', [True, True])
    save([shot('planned')], 'planned', [False, False])
    save([shot('skipped')], 'skipped', [False, False])
    save([{'kind': 'shot', 'id': shot_id, 'changes': {'framing': '近景'}}], 'skipped', [False, False])
    before = save([check(0, True)], 'planned', [True, False])
    with pytest.raises(ServiceError) as error:
        service.execute(owner, pid, command('edit', before.current_revision, patches=[shot('planned'), check(0, True)]))
    assert error.value.code == 'planning_progress_conflict'
    assert service.get(owner, pid).model_dump() == before.model_dump(exclude={'replayed'})


def test_only_shot_two_regenerates_other_hashes_unchanged(context, monkeypatch):
    service, owner, pid, p = seed(context)
    sid = p['storyboard_shots'][1]['id']
    task_seen = []
    def provider(task):
        task_seen.append(task)
        return {'patches': [{'kind': 'shot', 'id': sid, 'changes': {'action': '低机位拍摄投篮后的动作'}}]}, {'model': 'fixture-only'}
    monkeypatch.setattr(service, '_model', provider)
    updated = service.execute(owner, pid, command('regenerate', 1, instruction='只改镜头2', targets=[{'kind': 'shot', 'id': sid}])).plan.model_dump()
    assert updated['storyboard_shots'][1]['action'] != p['storyboard_shots'][1]['action']
    for name in ['script', 'checklist']:
        assert digest(updated[name]) == digest(p[name])
    for i in [0, 2]:
        assert digest(updated['storyboard_shots'][i]) == digest(p['storyboard_shots'][i])
    assert len(task_seen[0]['selected_objects']) == 1
    assert [s['id'] for s in updated['storyboard_shots']] == [s['id'] for s in p['storyboard_shots']]


@pytest.mark.parametrize('kind', ['plan', 'script', 'shot', 'checklist'])
def test_invalid_reference_does_not_call_provider(context, monkeypatch, kind):
    service, owner, pid, p = seed(context)
    def fail(task):
        pytest.fail('invalid reference must be rejected before provider call')
    monkeypatch.setattr(service, '_model', fail)
    with pytest.raises(ServiceError) as e:
        service.execute(owner, pid, command('regenerate', 1, instruction='修改', targets=[{'kind': kind, 'id': 'missing'}]))
    assert e.value.code == 'invalid_reference'
    assert service.get(owner, pid).plan.model_dump() == p


def test_hand_protection_and_explicit_unlock(context, monkeypatch):
    service, owner, pid, p = seed(context)
    t = {'kind': 'script', 'id': p['script'][0]['id']}
    service.execute(owner, pid, command('edit', 1, patches=[{**t, 'changes': {'text': '用户脚本'}}]))
    monkeypatch.setattr(service, '_model', lambda task: ({'patches': [{**t, 'changes': {'text': 'AI重写'}}]}, {}))
    with pytest.raises(ServiceError) as e:
        service.execute(owner, pid, command('regenerate', 2, instruction='重写', targets=[t]))
    assert e.value.code == 'protected_property'
    assert service.get(owner, pid).plan.script[0].text == '用户脚本'
    service.execute(owner, pid, command('protect', 2, targets=[t], protected_fields=['text'], protect=False))
    assert service.execute(owner, pid, command('regenerate', 3, instruction='重写', targets=[t])).plan.script[0].text == 'AI重写'


@pytest.mark.parametrize('kind', ['script', 'checklist', 'plan'])
def test_natural_language_edits_each_artifact(context, monkeypatch, kind):
    service, owner, pid, p = seed(context)
    t = {'kind': kind, 'id': 'plan' if kind == 'plan' else p[kind][0]['id']}
    changes = {'narrative': '围绕团队合作'} if kind == 'plan' else {'text': '围绕团队合作'}
    monkeypatch.setattr(service, '_model', lambda task: ({'patches': [{**t, 'changes': changes}]}, {}))
    result = service.execute(owner, pid, command('regenerate', 1, instruction='强调团队合作', targets=[t]))
    assert result.current_revision == 2


@pytest.mark.parametrize('failure', ['out_of_scope', 'bad_reference', 'provider_error', 'invalid_json_shape'])
def test_failed_model_keeps_old_plan(context, monkeypatch, failure):
    service, owner, pid, p = seed(context)
    t = {'kind': 'shot', 'id': p['storyboard_shots'][0]['id']}
    def provider(task):
        if failure == 'provider_error':
            raise ServiceError(502, 'planning_provider_failed', 'fixture timeout')
        if failure == 'invalid_json_shape':
            return {'not_patches': []}, {}
        if failure == 'out_of_scope':
            return {'patches': [{'kind': 'shot', 'id': p['storyboard_shots'][1]['id'], 'changes': {'action': '错误覆盖'}}]}, {}
        return {'patches': [{**t, 'changes': {'shot_ids': ['invented']}}]}, {}
    monkeypatch.setattr(service, '_model', provider)
    with pytest.raises(ServiceError):
        service.execute(owner, pid, command('regenerate', 1, instruction='只改此镜', targets=[t]))
    assert service.get(owner, pid).plan.model_dump() == p


def test_stale_http_409_and_csrf_and_owner_isolation(context):
    app, client, headers, pid, _ = context
    service, owner, pid, p = seed(context)
    cmd = command('edit', 0, patches=[{'kind': 'plan', 'id': 'plan', 'changes': {'narrative': '草稿'}}])
    response = client.post(f'/api/projects/{pid}/plan-commands', headers=headers, json=cmd.model_dump())
    assert response.status_code == 409 and response.json()['current_revision'] == 1
    assert client.post(f'/api/projects/{pid}/plan-commands', json=cmd.model_dump()).status_code == 403
    with TestClient(app) as other:
        assert other.get(f'/api/projects/{pid}/plans').status_code == 401
        assert other.post('/api/auth/register', headers={'Origin': 'http://testserver'}, json={'username': 'du09-other', 'password': 'aiclip-test-password-2026'}).status_code == 201
        assert other.get(f'/api/projects/{pid}/plans').status_code == 404
        assert other.post(f'/api/projects/{pid}/plan-commands', headers={'X-CSRF-Token': other.cookies[CSRF_COOKIE]}, json=cmd.model_dump()).status_code == 404


def test_idempotency_replay_does_not_repeat_provider(context):
    app, client, headers, pid, calls = context
    service = app.state.shooting_service
    owner = client.get('/api/auth/me').json()['user']['user_id']
    c = command('generate', goal='校园运动会')
    a = service.execute(owner, pid, c)
    b = service.execute(owner, pid, c)
    assert len(calls) == 1 and b.replayed and a.plan == b.plan
    altered = c.model_copy(update={'goal': '不同创意'})
    with pytest.raises(ServiceError) as e:
        service.execute(owner, pid, altered)
    assert e.value.code == 'idempotency_conflict'


def test_duplicate_inflight_call_is_reserved_once(context, monkeypatch):
    app, client, headers, pid, _ = context
    service = app.state.shooting_service
    owner = client.get('/api/auth/me').json()['user']['user_id']
    started, release = threading.Event(), threading.Event()
    calls = []
    def provider(task):
        calls.append(task); started.set(); assert release.wait(5)
        return sample(), {}
    monkeypatch.setattr(service, '_model', provider)
    c = command('generate', goal='校园运动会')
    with ThreadPoolExecutor(2) as pool:
        future = pool.submit(service.execute, owner, pid, c)
        assert started.wait(5)
        try:
            with pytest.raises(ServiceError) as e:
                service.execute(owner, pid, c)
            assert e.value.code == 'planning_request_running'
        finally:
            release.set()
        assert future.result().current_revision == 1
    assert len(calls) == 1


def test_concurrent_same_version_only_one_commits(context):
    service, owner, pid, p = seed(context)
    def attempt(i):
        try:
            return service.execute(owner, pid, command('edit', 1, patches=[{'kind': 'plan', 'id': 'plan', 'changes': {'narrative': f'版本{i}'}}])).current_revision
        except ServiceError as e:
            return e.status_code, e.current_revision
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(attempt, [1, 2]))
    assert 2 in results and (409, 2) in results


def test_partial_write_failure_rolls_back_plan_audit_and_project(context):
    service, owner, pid, p = seed(context)
    before_project = service.projects.get(owner, pid)
    with service.database.write() as c:
        c.execute("CREATE TRIGGER fail_du09 BEFORE INSERT ON project_documents WHEN NEW.kind='shooting_command' BEGIN SELECT RAISE(ABORT,'injected audit failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        service.execute(owner, pid, command('edit', 1, patches=[{'kind': 'plan', 'id': 'plan', 'changes': {'narrative': '不能残留'}}]))
    assert service.get(owner, pid).plan.model_dump() == p
    assert service.projects.get(owner, pid) == before_project
    with service.database.read() as c:
        assert c.execute("SELECT COUNT(*) FROM project_documents WHERE kind='shooting_plan' AND project_id=?", (pid,)).fetchone()[0] == 1


def test_invalid_manual_reference_rolls_back(context):
    service, owner, pid, p = seed(context)
    with pytest.raises(ServiceError) as e:
        service.execute(owner, pid, command('edit', 1, patches=[{'kind': 'script', 'id': p['script'][0]['id'], 'changes': {'shot_ids': ['missing']}}]))
    assert e.value.code == 'planning_invalid'
    assert service.get(owner, pid).plan.model_dump() == p


@pytest.mark.parametrize('change', [{'version': True}, {'script': []}, {'storyboard_shots': []}, {'checklist': []}])
def test_invalid_schema_examples(change):
    with pytest.raises(ValidationError):
        ShootingPlan.model_validate({**sample(), **change})


def test_missing_provider_never_produces_fake_plan(context):
    app, client, headers, pid, _ = context
    service = app.state.shooting_service
    actual = ShootingService(service.database, service.projects, Settings(data_dir=service.settings.data_dir))
    owner = client.get('/api/auth/me').json()['user']['user_id']
    with pytest.raises(ServiceError) as e:
        actual.execute(owner, pid, command('generate', goal='校园活动'))
    assert e.value.code == 'provider_not_configured'
    assert actual.get(owner, pid).plan is None


def test_stage_switch_keeps_plan_and_direct_assets_needs_no_plan(context):
    app, client, headers, pid, _ = context
    service, owner, pid, p = seed(context)
    project = client.get(f'/api/projects/{pid}').json()
    response = client.patch(f'/api/projects/{pid}', headers=headers, json={'active_stage': 'assets', 'expected_revision': project['project_revision']})
    assert response.status_code == 200
    assert service.get(owner, pid).plan.model_dump() == p
    direct = client.post('/api/projects', headers=headers, json={'name': '直接素材开剪', 'start_mode': 'assets'}).json()
    assert direct['active_stage'] == 'assets'
    assert client.get(f"/api/projects/{direct['project_id']}/plans").json()['plan'] is None


@pytest.mark.parametrize('response_kind', ['fenced_json', 'invalid_json', 'oversized'])
def test_actual_provider_adapter_parses_or_rejects_bounded_text(context, monkeypatch, response_kind):
    import json
    from dataclasses import replace
    import server.shooting as module
    app, client, headers, pid, _ = context
    original = app.state.shooting_service
    settings = replace(original.settings, dashscope_api_key='fixture-key-only')
    service = ShootingService(original.database, original.projects, settings)
    text = '```json\n' + json.dumps(sample()) + '\n```' if response_kind == 'fenced_json' else '{broken' if response_kind == 'invalid_json' else 'x' * (512 * 1024 + 1)
    monkeypatch.setattr(module, 'call_model', lambda *args, **kwargs: (text, 0.01))
    owner = client.get('/api/auth/me').json()['user']['user_id']
    if response_kind == 'fenced_json':
        assert service.execute(owner, pid, command('generate', goal='校园活动')).current_revision == 1
    else:
        with pytest.raises(ServiceError) as e:
            service.execute(owner, pid, command('generate', goal='校园活动'))
        assert e.value.code == 'planning_provider_failed'
        assert service.get(owner, pid).plan is None


def test_model_url_and_capacity_are_enforced_before_call(context, monkeypatch):
    from dataclasses import replace
    import server.shooting as module
    app, client, headers, pid, _ = context
    original = app.state.shooting_service
    settings = replace(original.settings, dashscope_api_key='fixture-key-only', analysis_api_url='http://external.invalid/analysis')
    service = ShootingService(original.database, original.projects, settings)
    monkeypatch.setattr(module, 'call_model', lambda *args, **kwargs: pytest.fail('must reject before model I/O'))
    with pytest.raises(ServiceError) as e:
        service._model({})
    assert e.value.code == 'provider_url_invalid'
    service = ShootingService(original.database, original.projects, replace(settings, analysis_api_url='https://example.invalid/analysis'))
    assert service._slots.acquire(blocking=False)
    try:
        with pytest.raises(ServiceError) as e:
            service._model({})
        assert e.value.status_code == 429
    finally:
        service._slots.release()


def test_planning_conflict_schema_handles_preplan_inflight_and_stale(context):
    from server.shooting_models import PlanningConflictResponse
    assert PlanningConflictResponse.model_validate({'code': 'planning_request_running', 'message': '处理中', 'trace_id': 't', 'retryable': True}).current_revision is None
    assert PlanningConflictResponse.model_validate({'code': 'planning_revision_conflict', 'message': '冲突', 'trace_id': 't', 'retryable': False, 'current_revision': 0}).current_revision == 0
    schema = context[0].openapi()
    ref = schema['paths']['/api/projects/{project_id}/plan-commands']['post']['responses']['409']['content']['application/json']['schema']['$ref']
    assert ref.endswith('/PlanningConflictResponse')
