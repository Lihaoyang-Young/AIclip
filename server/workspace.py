"""Consistent single-snapshot reader for GET /api/projects/{id}/workspace.

The aggregate response (project, state, Timeline, assets, jobs, artifacts and
plan documents) must be read inside one SQLite read transaction; assembling it
from independent connections can mix an old Timeline revision with a newly
succeeded job from a later commit.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from server.artifacts import ArtifactService
from server.assets import AssetService
from server.database import Database
from server.jobs import JobService
from server.models import WorkspaceResponse
from server.plans import PlanService
from server.services import (
    ProjectService,
    ResourceNotFound,
    ServiceError,
    _json_loads,
    _project_response,
)
from server.timeline import TimelineService


def _after_timeline_read(
    connection: sqlite3.Connection, owner_id: str, project_id: str,
    timeline_ref: dict[str, Any] | None,
) -> None:
    """Test seam called after the snapshot has read project/state/Timeline."""


class WorkspaceReader:
    def __init__(
        self,
        database: Database,
        projects: ProjectService,
        assets: AssetService,
        jobs: JobService,
        artifacts: ArtifactService,
        plans: PlanService,
        timelines: TimelineService,
    ) -> None:
        self.database = database
        self.projects = projects
        self.assets = assets
        self.jobs = jobs
        self.artifacts = artifacts
        self.plans = plans
        self.timelines = timelines

    def read(self, owner_id: str, project_id: str) -> WorkspaceResponse:
        with self.database.read_snapshot() as connection:
            return self._read_in_snapshot(connection, owner_id, project_id)

    @staticmethod
    def _document(
        connection: sqlite3.Connection, owner_id: str, project_id: str,
        ref: dict[str, Any],
    ) -> dict[str, Any]:
        row = connection.execute(
            "SELECT * FROM project_documents WHERE project_id = ? AND owner_id = ? "
            "AND kind = ? AND revision = ?",
            (project_id, owner_id, ref["kind"], ref["revision"]),
        ).fetchone()
        if row is None or row["payload_hash"] != ref["hash"]:
            raise ResourceNotFound("project")
        payload = _json_loads(row["payload_json"])
        if not isinstance(payload, dict):
            raise ServiceError(500, "plan_invalid", "计划文档损坏")
        return payload

    def _plan_fields(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
        state: dict[str, Any],
    ) -> dict[str, Any]:
        creation = None
        edit = None
        if state.get("creation_plan_ref"):
            creation_payload = self._document(
                connection, owner_id, project_id, state["creation_plan_ref"],
            )
            creation = {
                **creation_payload["plan"],
                "asset_bindings": creation_payload["asset_bindings"],
            }
        if state.get("edit_plan_ref"):
            payload = self._document(
                connection, owner_id, project_id, state["edit_plan_ref"],
            )
            edit = {key: value for key, value in payload.items() if key != "raw_plan"}
        conversation: list[Any] = []
        if state.get("conversation_ref"):
            conversation_payload = self._document(
                connection, owner_id, project_id, state["conversation_ref"],
            )
            conversation = conversation_payload.get("messages", [])
        analysis = state.get("analysis_settings", {})
        pending = {
            "creation_review": "creation",
            "preference_review": "preference",
            "cut_review": "cut",
        }.get(state.get("workflow_stage"))
        return {
            "workflow_mode": state.get("workflow_mode", "collaborative"),
            "workflow_stage": state.get("workflow_stage", "assess"),
            "pending_milestone": pending,
            "goal": analysis.get("goal", ""),
            "target_duration_us": analysis.get("target_duration_us"),
            "prompt": analysis.get("prompt"),
            "render_options": state.get("export_settings", {}),
            "conversation": conversation,
            "creation_plan": creation,
            "edit_plan": edit,
            "creation_plan_ref": state.get("creation_plan_ref"),
            "edit_plan_ref": state.get("edit_plan_ref"),
            "last_success_artifact_id": state.get("last_success_artifact_id"),
        }

    def _read_in_snapshot(
        self, connection: sqlite3.Connection, owner_id: str, project_id: str,
    ) -> WorkspaceResponse:
        project_row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ? AND owner_id = ? AND status = 'active'",
            (project_id, owner_id),
        ).fetchone()
        if project_row is None:
            raise ResourceNotFound("project")
        state = self.plans._state(project_row)
        timeline = None
        timeline_ref = None
        active_ref = state.get("active_timeline_ref")
        if active_ref:
            timeline = self.timelines._load_ref(connection, project_id, active_ref)
            timeline_ref = active_ref
        _after_timeline_read(connection, owner_id, project_id, timeline_ref)
        asset_rows = connection.execute(
            "SELECT * FROM assets WHERE project_id = ? AND owner_id = ? "
            "ORDER BY created_at ASC, asset_id ASC",
            (project_id, owner_id),
        ).fetchall()
        asset_items = [self.assets._response(row) for row in asset_rows]
        job_rows = connection.execute(
            "SELECT * FROM jobs WHERE project_id = ? AND owner_id = ? "
            "ORDER BY created_at ASC, job_id ASC",
            (project_id, owner_id),
        ).fetchall()
        job_items = [self.jobs._response(row) for row in job_rows]
        artifact_rows = connection.execute(
            "SELECT * FROM artifacts WHERE project_id = ? AND owner_id = ? "
            "AND status = 'ready' AND kind = 'render' ORDER BY created_at DESC, artifact_id DESC",
            (project_id, owner_id),
        ).fetchall()
        current_id = state.get("last_success_artifact_id")
        if current_id:
            current_job = connection.execute(
                "SELECT j.input_hash FROM jobs j JOIN artifacts a ON a.job_id = j.job_id "
                "WHERE a.artifact_id = ? AND a.project_id = ? AND a.owner_id = ? "
                "AND j.status = 'succeeded'",
                (current_id, project_id, owner_id),
            ).fetchone()
            if current_job is None or current_job["input_hash"] != state.get("render_input_hash"):
                current_id = None
        artifact_items = [
            self.artifacts._response(row, current_id) for row in artifact_rows
        ]
        # DU06 previews are a separate collection, never last-success renders.
        # Keep them on this same E7 read transaction, including during publish.
        preview_rows = connection.execute(
            "SELECT * FROM artifacts WHERE project_id = ? AND owner_id = ? "
            "AND status = 'ready' AND kind = 'preview' "
            "ORDER BY created_at DESC, artifact_id DESC",
            (project_id, owner_id),
        ).fetchall()
        return WorkspaceResponse(
            project=_project_response(project_row),
            assets=asset_items,
            jobs=job_items,
            artifacts=artifact_items,
            preview_artifacts=[self.artifacts._response(row, None) for row in preview_rows],
            timeline=timeline,
            timeline_ref=timeline_ref,
            **self._plan_fields(connection, owner_id, project_id, state),
        )
