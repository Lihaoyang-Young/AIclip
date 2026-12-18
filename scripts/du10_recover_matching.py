"""List/interrupt crashed matching claims after stopping API processes.

Does not reissue a model request. Check provider billing first when uncertain.
"""
import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.config import Settings
from server.database import Database
from server.services import _json_loads, _json_dumps, _now_text
from server.shooting import digest

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project', required=True)
    p.add_argument('--interrupt')
    p.add_argument('--expected-hash')
    p.add_argument('--api-stopped', action='store_true')
    a = p.parse_args()
    db = Database(Settings.from_env())
    with db.write() as c:
        rows = c.execute("SELECT kind,payload_json FROM project_documents WHERE project_id=? AND kind LIKE 'matching_request_%'", (a.project,)).fetchall()
        for row in rows:
            value = _json_loads(row['payload_json'])
            if row['kind'] == a.interrupt:
                if not a.api_stopped or a.expected_hash != value['hash'] or value['status'] != 'running':
                    p.error('必须先停止API、核对账单，并提供running记录的完整hash与--api-stopped')
                value.update(status='interrupted', interrupted_at=_now_text(), reason='operator_checked_api_stopped')
                c.execute('UPDATE project_documents SET payload_json=?,payload_hash=? WHERE project_id=? AND kind=?', (_json_dumps(value),digest(value),a.project,row['kind']))
            if value['status'] == 'running' or row['kind'] == a.interrupt:
                print(_json_dumps({'kind':row['kind'],**value}))
        if a.interrupt and not any(row['kind'] == a.interrupt for row in rows):
            p.error('未找到指定请求，未修改记录')

if __name__ == '__main__': main()
