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
