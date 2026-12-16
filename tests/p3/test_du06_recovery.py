"""Recovery integration: DU06 workspace fields must retain DU05 E7 snapshots."""
from __future__ import annotations

import threading

from server.effects import registry
from tests.p3.test_du05 import (
    AgentProvider, _add, _csrf, _job_by_id, _prepare_stack, _workspace,
)


def test_du06_workspace_registry_and_preview_share_read_snapshot(tmp_path, monkeypatch):
    import server.workspace as workspace_module

    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU06RecoverySnapshot",
        )
        with client:
            current = _add(client, pid, current, assets[0], key="snapshot-add")
            before = _workspace(client, pid)
            assert before["effect_registry"] == registry()
            assert before["preview_artifacts"] == []
            response = client.post(f"/api/projects/{pid}/preview-jobs", json={
                "timeline_id": current["timeline"]["id"],
                "expected_revision": current["timeline"]["revision"],
                "idempotency_key": "snapshot-preview",
            }, headers=_csrf(client))
            assert response.status_code == 202, response.text
            job_id = response.json()["job"]["job_id"]
            called = []

            def publish_after_timeline_read(connection, owner_id, project_id, ref):
                assert connection.in_transaction
                assert project_id == pid
                assert ref == before["timeline_ref"]
                called.append(True)
                result = []
                thread = threading.Thread(
                    target=lambda: result.append(worker.run_once()), daemon=True,
                )
                thread.start()
                thread.join(20)
                assert not thread.is_alive()
                assert result == [True]

            with monkeypatch.context() as m:
                m.setattr(workspace_module, "_after_timeline_read", publish_after_timeline_read)
                old = _workspace(client, pid)
            assert called == [True]
            assert old["effect_registry"] == registry()
            assert old["preview_artifacts"] == []
            assert _job_by_id(old, job_id)["status"] == "queued"
            new = _workspace(client, pid)
            job = _job_by_id(new, job_id)
            assert job["status"] == "succeeded", job
            assert new["timeline_ref"] == old["timeline_ref"] == before["timeline_ref"]
            assert new["effect_registry"] == registry()
            assert new["artifacts"] == []
            assert new["last_success_artifact_id"] is None
            assert len(new["preview_artifacts"]) == 1
            preview = new["preview_artifacts"][0]
            assert preview["artifact_id"] == job["result"]["artifact_id"]
            assert preview["kind"] == "preview"
            assert preview["revision"] == new["timeline"]["revision"]
            assert preview["current"] is False  # never a formal deliverable
            assert client.get(preview["download_url"]).status_code == 200
