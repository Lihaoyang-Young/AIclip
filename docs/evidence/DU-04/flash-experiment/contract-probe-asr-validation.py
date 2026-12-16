"""Probe: ASR caption row validation bypass in selection -> Timeline conversion."""
from __future__ import annotations

from contract_probe_common import (
    Provider,
    _approve,
    _client,
    _create_assessment,
    _create_project,
    _make_video,
    _register,
    _upload,
    _workspace,
    cleanup,
    clip_list,
    emit,
    git_state,
    job_by_id,
    make_app,
    make_workdir,
    worker,
)


def run_case(name: str, sentence_text) -> dict:
    tmp = make_workdir(f"asr-{name}")
    try:
        with Provider() as provider:
            app = make_app(tmp, provider)
            client = _client(app)
            w = worker(app)
            with client:
                _register(client, f"ContractASR{name}")
                project = _create_project(client, f"ContractASR{name}")
                pid = project["project_id"]
                video = _make_video(tmp / "one.mp4", duration=1)
                asset = _upload(client, pid, video, expected_revision=1, key="video-1")
                _create_assessment(
                    client, pid, asset["asset_id"], key=f"assess-{name}",
                    mode="collaborative", subtitles=True,
                )
                assert w.run_once() is True
                _approve(client, pid, "creation")
                selection = next(
                    job for job in _workspace(client, pid)["jobs"]
                    if job["type"] == "selection" and job["status"] == "queued"
                )
                provider.asr_sentences = [{
                    "begin_time": 0,
                    "end_time": 500,
                    "text": sentence_text,
                    "sentence_end": True,
                }]
                calls_before = (provider.analysis_calls, provider.asr_calls)
                assert w.run_once() is True
                job = job_by_id(client, pid, selection["job_id"])
                ws = _workspace(client, pid)
                timeline = ws.get("timeline")
                subtitles = clip_list(timeline, "subtitle") if timeline else []
                with app.state.database.read() as connection:
                    docs = {
                        row["kind"]: row["n"]
                        for row in connection.execute(
                            "SELECT kind, COUNT(*) AS n FROM project_documents WHERE project_id = ? GROUP BY kind",
                            (pid,),
                        ).fetchall()
                    }
                return {
                    "scenario": f"asr_text_{name}",
                    "asr_sentence_text_sent": sentence_text,
                    "provider_calls_before_selection_worker": calls_before,
                    "provider_calls_after_selection_worker": {
                        "analysis": provider.analysis_calls,
                        "asr": provider.asr_calls,
                    },
                    "selection_job": {
                        "status": job["status"],
                        "error_code": job["error_code"],
                        "error_message": job["error_message"],
                    },
                    "workspace_after_selection": {
                        "timeline_revision": timeline["revision"] if timeline else None,
                        "edit_plan_ref": ws.get("edit_plan_ref"),
                        "workflow_stage": ws.get("workflow_stage"),
                        "documents": docs,
                        "subtitle_clips": [
                            {"text": clip.get("text"), "source_in": clip.get("source_in"),
                             "source_out": clip.get("source_out"), "timeline_start": clip.get("timeline_start")}
                            for clip in subtitles
                        ],
                    },
                }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("asr-caption-validation-bypass", {
        "git": git_state(),
        "null_text": run_case("Null", None),
        "empty_text": run_case("Empty", ""),
    })
