from __future__ import annotations

from dataclasses import dataclass, field
import json

import pytest

from usr.plugins.ciq_audit_trail.helpers.cost_extractor import extract_cost


@dataclass
class FakeLogItem:
    type: str = "agent"
    heading: str = ""
    content: str = ""
    kvps: dict | None = None


@dataclass
class FakeLog:
    logs: list[FakeLogItem] = field(default_factory=list)


@dataclass
class FakeContext:
    id: str = "ctx-1"
    project_name: str = "demo"
    log: FakeLog = field(default_factory=FakeLog)


@dataclass
class FakeModel:
    name: str


@dataclass
class FakeConfig:
    profile: str = "developer"
    chat_model: FakeModel = field(default_factory=lambda: FakeModel("claude-3-5-sonnet"))


@dataclass
class FakeLoopData:
    user_message: object
    last_response: str


@dataclass
class FakeUserMessage:
    message: str


@dataclass
class FakeAgent:
    context: FakeContext = field(default_factory=FakeContext)
    config: FakeConfig = field(default_factory=FakeConfig)
    _plugin_config: dict = field(default_factory=lambda: {
        "enabled": True,
        "cost_log_fetch_count": 100,
        "default_cost_model": "claude-3-5-sonnet",
    })


@pytest.mark.asyncio
async def test_extract_cost_prefers_log_usage_fields() -> None:
    agent = FakeAgent()
    agent.context.log.logs.append(
        FakeLogItem(
            kvps={
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 30,
                    "total_cost": 0.0042,
                }
            }
        )
    )

    breakdown = await extract_cost(
        agent,
        FakeLoopData(user_message=FakeUserMessage("hello"), last_response="done"),
        agent._plugin_config,
    )

    assert breakdown.prompt_tokens == 120
    assert breakdown.completion_tokens == 30
    assert breakdown.cost_usd == 0.0042
    assert breakdown.estimated is False


@pytest.mark.asyncio
async def test_extract_cost_falls_back_to_estimate() -> None:
    agent = FakeAgent()
    agent.context.log.logs.append(FakeLogItem(content=json.dumps({"message": "no usage here"})))

    breakdown = await extract_cost(
        agent,
        FakeLoopData(
            user_message=FakeUserMessage("please write a release note"),
            last_response="release note completed",
        ),
        agent._plugin_config,
    )

    assert breakdown.prompt_tokens is not None
    assert breakdown.completion_tokens is not None
    assert breakdown.cost_usd is not None
    assert breakdown.estimated is True
