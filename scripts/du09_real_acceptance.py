"""Real DU-09 model/API probe. No offline substitute; secrets never enter artifacts.

python scripts/du09_real_acceptance.py --env-file .env --output outputs/du09-real
The explicit private env file is optional. Production Settings still use only
process environment; this acceptance runner does not change server defaults.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--env-file', type=Path)
    parser.add_argument('--output', type=Path, default=Path('outputs/du09-real'))
    args = parser.parse_args()
    if args.env_file:
        from core.analyzer import _read_env_file
        for key, value in _read_env_file(args.env_file).items():
            if key in {'DASHSCOPE_API_KEY', 'AICLIP_MODEL', 'AICLIP_API_URL', 'AICLIP_TIMEOUT_S'}:
                os.environ[key] = value
    os.environ.setdefault('AICLIP_TIMEOUT_S', '60')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    result = {'provider': 'real', 'status': 'running', 'failures': []}
    def write(name, value):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    if not os.environ.get('DASHSCOPE_API_KEY'):
        result.update(status='blocked', failures=['provider_not_configured'])
        write('result.json', result)
        print('BLOCKED: provider_not_configured')
        return 2
    from fastapi.testclient import TestClient
    import server.shooting as module
    from server.app import create_app, CSRF_COOKIE
    actual_call = module.call_model
    calls = []
    def capture(payload, *positional, **kwargs):
        # Do not serialize positional args or kwargs: these contain credentials.
        record = {'model': payload['model'], 'request': payload, 'provider': 'real'}
        calls.append(record)
        try:
            text, elapsed = actual_call(payload, *positional, **kwargs)
            record.update(response=text, elapsed_s=elapsed)
            return text, elapsed
        except Exception as exc:
            record['failure_type'] = type(exc).__name__
            raise
        finally:
            write('provider-calls.json', calls)
    module.call_model = capture
    app = create_app(data_dir=output / 'private-data', secure_cookies=False)
    try:
        with TestClient(app) as client:
            signup = client.post('/api/auth/register', headers={'Origin': 'http://testserver'}, json={'username': 'real-' + uuid.uuid4().hex[:12], 'password': uuid.uuid4().hex})
            assert signup.status_code == 201
            headers = {'X-CSRF-Token': client.cookies[CSRF_COOKIE]}
            pid = client.post('/api/projects', headers=headers, json={'name': 'DU09真实规划验收', 'start_mode': 'idea'}).json()['project_id']
            prefix = f'/api/projects/{pid}'
            def send(action, revision, **kwargs):
                return client.post(prefix + '/plan-commands', headers=headers, json={'action': action, 'expected_revision': revision, 'idempotency_key': uuid.uuid4().hex, **kwargs})
            generated = send('generate', 0, goal='记录校园篮球赛，面向同学，用手机拍摄一分钟短片，突出比赛经过与团队合作。')
            write('generation-response.json', generated.json())
            if generated.status_code != 200:
                result.update(status='blocked', failures=[generated.json().get('code', 'generation_failed')])
                return 2
            p = generated.json()['plan']
            write('plan-before.json', p)
            shot = p['storyboard_shots'][min(1, len(p['storyboard_shots']) - 1)]
            script = p['script'][0]
            edited = send('edit', p['version'], patches=[
                {'kind': 'script', 'id': script['id'], 'changes': {'text': script['text'] + '（现场补充：请保留最后的击掌。）'}},
                {'kind': 'shot', 'id': shot['id'], 'changes': {'framing': '近景', 'status': 'filmed'}},
            ])
            assert edited.status_code == 200, edited.text
            write('plan-manual.json', edited.json())
            target = {'kind': 'shot', 'id': shot['id']}
            regenerated = send('regenerate', edited.json()['current_revision'], instruction='只调整这个镜头的动作指导，让新手更容易执行；保留手工修改的景别与拍摄状态。', targets=[target])
            write('regeneration-response.json', regenerated.json())
            assert regenerated.status_code == 200, regenerated.text
            assert regenerated.json()['plan']['storyboard_shots'][min(1, len(p['storyboard_shots']) - 1)]['framing'] == '近景'
            final = client.get(prefix + '/plans').json()
            write('plan-after.json', final)
            old = edited.json()['plan']
            new = final['plan']
            assert new['script'] == old['script'] and new['checklist'] == old['checklist']
            assert [s for s in new['storyboard_shots'] if s['id'] != shot['id']] == [s for s in old['storyboard_shots'] if s['id'] != shot['id']]
            assert final['progress']['filmed'] == 1
            result.update(status='passed', model_calls=len(calls), plan_version=final['current_revision'], filmed=final['progress']['filmed'])
            return 0
    except Exception as exc:
        result.update(status='failed', failures=[type(exc).__name__])
        return 1
    finally:
        module.call_model = actual_call
        write('result.json', result)
        print(json.dumps(result, ensure_ascii=False))

if __name__ == '__main__':
    raise SystemExit(main())
