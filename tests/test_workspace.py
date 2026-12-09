import json

import pytest

from core import workspace
from core.creation import ASSESSMENT_CONTRACT
from core.scene import load_skills
from core.schemas import JobResult, RenderOptions, Source, Upload
from core.validator import review_plan
from core.workflow import PRESET_ID


def _assessment(skill, source_id="video_01", missing=False):
    steps = [
        {"node": node, "source_ids": [source_id], "evidence": "已核对原片画面"}
        for node in skill.nodes
    ]
    if missing:
        steps[-1] = {
            "node": skill.nodes[-1], "source_ids": [], "action": "一段活动结束的镜头",
            "purpose": "给活动收尾", "fallback": "在活动画面结束",
        }
    return json.dumps({"summary": "素材评估", "steps": steps})


def _edit(source_id="video_01", end=2):
    return json.dumps({"workflow_id": PRESET_ID, "clips": [
        {"source_id": source_id, "start": 0, "end": end, "reason": "保留活动画面"},
    ]})


def test_skill_snapshot_and_bounded_repairs(tmp_path):
    campus = load_skills()["campus"]
    skill = campus.customize(target_s=2, pace="fast")
    assert campus.target_s == 30 and skill.version == campus.version
    with pytest.raises(ValueError, match="不能覆盖"):
        campus.customize(nodes=())
    sources = [Source("video_01", tmp_path / "video_01.mp4", 2)]
    reviewed = review_plan(f"```json\n{_edit(end=2.03)}\n```", sources, PRESET_ID, 3, skill)
    assert reviewed.revision == 4 and reviewed.plan.clips[0].end == 2
    assert [issue.code for issue in reviewed.repairs] == ["JSON_FENCE", "BOUNDARY_ROUNDING"]
    assert review_plan(_edit(end=9), sources, PRESET_ID, 3, skill).issue.code == "TIME_RANGE"
    assert review_plan(_edit("other"), sources, PRESET_ID, 3, skill).issue.code == "SOURCE_UNKNOWN"


def test_agent_can_query_task_sources_before_assembling(tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    path = folder / "video_01.mp4"
    skill = load_skills()["campus"].customize(target_s=2)
    monkeypatch.setattr(workspace, "probe_uploads", lambda _: [Source("video_01", path, 2, True, 0.25)])
    job = workspace.Workspace(tmp_path)
    job.assess((Upload("video_01", path),), "记录活动", skill, RenderOptions(),
               assessor=lambda *args, **kwargs: _assessment(skill))
    job.approve("creation", job.creation.revision)
    prompts = []

    def selector(*args, prompt_override, **kwargs):
        prompts.append(prompt_override)
        if len(prompts) == 1:
            return '{"tool":"inspect_sources","source_ids":["video_01"]}'
        assert '"start": 0.25' in prompt_override
        return _edit().replace('"start": 0', '"start": 0.25')

    job.prepare_edit(selector=selector)
    assert job.stage == "cut_review"
    assert job.validation.plan.clips[0].start == 0.25
    assert any(event["action"] == "inspect_sources" and event["status"] == "returned" for event in job.events)


def test_speech_boundary_hint_is_used_before_cut_review(tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    path = folder / "video_01.mp4"
    skill = load_skills()["campus"].customize(target_s=10)
    monkeypatch.setattr(workspace, "probe_uploads", lambda _: [Source("video_01", path, 20, True)])
    monkeypatch.setattr(workspace, "transcribe_selected", lambda *args, **kwargs: ([
        {"source_id": "video_01", "start": 0, "end": 12, "sentence_stops": [8.977]},
    ], ()))
    job = workspace.Workspace(tmp_path)
    job.assess((Upload("video_01", path),), "Preserve complete spoken thoughts and original audio.",
               skill, RenderOptions(subtitles=True),
               assessor=lambda *args, **kwargs: _assessment(skill))
    job.approve("creation", job.creation.revision)

    def selector(*args, prompt_override, **kwargs):
        return _edit(end=8.977 if "8.977" in prompt_override else 10)

    job.prepare_edit(selector=selector)
    assert job.stage == "cut_review"
    assert job.validation.plan.clips[0].end == 8.977
    assert any(event.get("code") == "SPEECH_BOUNDARY" for event in job.events)


def test_dialogue_review_suggests_picture_tail_and_flags_isolated_question():
    from core.schemas import Clip, EditPlan

    plan = EditPlan(PRESET_ID, (Clip("video_01", 0, 10, "采访"), Clip("video_02", 4, 9, "现场")))
    rows = [
        {"source_id": "video_01", "start": 0, "end": 12, "sentence_stops": [9.1], "sentence_gaps": {9.1: 0}},
        {"source_id": "video_02", "start": 5, "end": 6, "text": "What are you doing?"},
        {"source_id": "video_02", "start": 8.5, "end": 9, "text": "An unrelated call."},
    ]
    hints = workspace._dialogue_review(plan, rows, review_questions=True)
    assert len(hints) == 2
    assert "audio_end=9.100" in hints[0]
    assert "5.000–6.000" in hints[1]


@pytest.mark.parametrize("recover", [True, False])
def test_assessment_retries_changed_node_name(tmp_path, monkeypatch, recover):
    folder = tmp_path / "input"
    folder.mkdir()
    path = folder / "video_01.mp4"
    skill = load_skills()["campus"]
    monkeypatch.setattr(workspace, "probe_uploads", lambda _: [Source("video_01", path, 20, True)])
    job = workspace.Workspace(tmp_path)
    prompts = []
    valid = _assessment(skill)
    invalid = valid.replace(json.dumps("结果或收尾"), json.dumps("结果收尾"))
    assert invalid != valid

    def assessor(*args, prompt_override, **kwargs):
        prompts.append(prompt_override)
        return valid if recover and len(prompts) == 2 else invalid

    if recover:
        job.assess((Upload("video_01", path),), "改剪开场", skill, RenderOptions(), assessor=assessor)
        assert job.stage == "creation_review"
        assert job.creation.steps[-1].node == "结果或收尾"
    else:
        with pytest.raises(ValueError, match="重试后仍未通过"):
            job.assess((Upload("video_01", path),), "改剪开场", skill, RenderOptions(), assessor=assessor)
        assert job.stage == "assess" and job.creation is None
    assert len(prompts) == 2 and "结果或收尾" in prompts[1]


@pytest.mark.parametrize("mode", ["auto", "collaborative", "fine"])
def test_stage_authorization_and_retained_artifact(mode, tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    path = folder / "video_01.mp4"
    path.touch()
    skill = load_skills()["campus"].customize(target_s=2)
    monkeypatch.setattr(workspace, "probe_uploads", lambda _: [Source("video_01", path.resolve(), 2)])

    calls = []

    def select(*args, response_contract=None, **kwargs):
        calls.append(kwargs["prompt_override"])
        return _assessment(skill, missing=True) if response_contract == ASSESSMENT_CONTRACT else _edit()

    def render(plan, sources, directory, options, **kwargs):
        output = directory / "output.mp4"
        output.write_bytes(b"known result")
        return JobResult("success", output, plan)

    monkeypatch.setattr(workspace, "analyze", select)
    monkeypatch.setattr(workspace, "publish_plan", render)
    job = workspace.Workspace(tmp_path)
    job.set_authorization(mode)
    with pytest.raises(PermissionError):
        job.render()
    job.assess((Upload("video_01", path),), "记录活动", skill, RenderOptions())
    initial = job.creation.revision
    if mode != "auto":
        with pytest.raises(PermissionError):
            job.approve("creation", initial, automatic=True)
        job.advance()
        assert job.stage == "creation_review"
        job.approve("creation", initial)
        job.advance()
        if mode == "fine":
            assert job.stage == "preference_review"
            with pytest.raises(PermissionError):
                job.approve("cut", job.validation.revision)
            job.approve("preference", job.validation.revision)
        assert job.stage == "cut_review"
        job.approve("cut", job.validation.revision)
    job.advance()
    assert job.stage == "complete" and len(calls) == 2
    output = job.last_success.output_path
    selected_revision = job.validation.revision

    job.invalidate()
    job.assess((Upload("video_01", path),), "改变目标", skill, RenderOptions())
    with pytest.raises(PermissionError):
        job.approve("creation", initial)
    with pytest.raises(PermissionError):
        job.approve("cut", selected_revision)
    if mode != "auto":
        job.approve("creation", job.creation.revision)

    def request_render(*args, **kwargs):
        return _edit().replace('{"workflow_id"', '{"tool":"render","workflow_id"')

    monkeypatch.setattr(workspace, "analyze", request_render)
    job.advance()
    assert job.stage == "prepare_edit" and "禁止的工具" in job.error
    assert any(event["action"] == "agent_tool" and event["status"] == "denied" for event in job.events)
    proposed = []

    def illegal(*args, **kwargs):
        proposed.append(kwargs["prompt_override"])
        return _edit("not_a_source")

    monkeypatch.setattr(workspace, "analyze", illegal)
    job.advance()
    assert job.stage == "prepare_edit" and len(proposed) == 2
    assert "SOURCE_UNKNOWN" in proposed[1] and job.error
    with pytest.raises(PermissionError):
        job.render()
    assert job.last_success.output_path == output and output.read_bytes() == b"known result"
    assert len(list(tmp_path.rglob("output.mp4"))) == 1
    assert any(event.get("code") == "SOURCE_UNKNOWN" for event in job.events)

    monkeypatch.setattr(workspace, "analyze", select)

    def fail_render(*args, **kwargs):
        raise RuntimeError("模拟渲染中断")

    monkeypatch.setattr(workspace, "publish_plan", fail_render)
    job.advance()
    if mode != "auto":
        if mode == "fine":
            job.approve("preference", job.validation.revision)
        job.approve("cut", job.validation.revision)
        job.advance()
    assert job.stage == "render" and job.error == "模拟渲染中断"
    assert job.last_success.output_path == output
    monkeypatch.setattr(workspace, "publish_plan", render)
    job.advance()
    assert job.stage == "complete" and job.last_success.output_path != output
    assert output.read_bytes() == b"known result"
    with pytest.raises(PermissionError):
        job.render()
