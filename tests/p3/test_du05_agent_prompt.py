"""Regression for command-shape ambiguity observed with the real Qwen model."""
import json

import pytest
from pydantic import ValidationError

from server.agent import AgentProposal, _AGENT_SYSTEM_PROMPT


def test_prompt_explains_required_flat_type_discriminator():
    assert '"type":"命令名"' in _AGENT_SYSTEM_PROMPT
    assert '禁止使用' in _AGENT_SYSTEM_PROMPT
    assert '{"set_audio":{' in _AGENT_SYSTEM_PROMPT
    example = '{"summary":"请求调整音量，受保护时等待用户批准","commands":[{"type":"set_audio","clip_id":"clip-example","volume":0.2}]}'
    assert example in _AGENT_SYSTEM_PROMPT
    proposal = AgentProposal.model_validate(json.loads(example))
    assert proposal.commands[0].type == 'set_audio'


def test_nested_command_shape_from_real_failure_remains_rejected():
    with pytest.raises(ValidationError):
        AgentProposal.model_validate({
            'summary': '候选音量修改',
            'commands': [{'set_audio': {'clip_id': 'clip-test', 'volume': 0.2}}],
        })


def test_linked_video_trim_example_matches_schema():
    example = '{"type":"trim_clip","clip_id":"clip-example","source_in":0,"source_out":1000000,"link_mode":"linked"}'
    assert example in _AGENT_SYSTEM_PROMPT
    command = AgentProposal.model_validate({'commands': [json.loads(example)]}).commands[0]
    assert command.source_out == 1_000_000 and command.timeline_end_us is None


@pytest.mark.parametrize("field,value,kind", [
    ("link_mode", "secret-invalid-mode", "literal_error"),
    ("source_out", "1000000", "int_type"),
    ("secret-key", "secret-value", "extra_forbidden"),
])
def test_trim_diagnostic_never_echoes_model_input(field, value, kind):
    from server.agent import _proposal_diagnostic
    with pytest.raises(ValidationError) as exc:
        AgentProposal.model_validate({"commands": [
            {"type": "trim_clip", "clip_id": "clip-private", field: value}
        ]})
    report = _proposal_diagnostic(exc.value)
    assert report["reason"] == kind
    assert report["path"] == ["commands", 0, "trim_clip", "unknown" if field == "secret-key" else field]
    assert "secret" not in str(report) and "private" not in str(report)
