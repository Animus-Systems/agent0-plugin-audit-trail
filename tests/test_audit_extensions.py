from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tempfile

import pytest

from agent import Agent, LoopData
from usr.plugins.ciq_audit_trail.extensions.python.agent_init._10_cleanup_stale_tickets import (
    AuditCleanupStaleTicketsExtension,
)
from usr.plugins.ciq_audit_trail.extensions.python.message_loop_start._10_audit_open_ticket import (
    AuditOpenTicketExtension,
)
from usr.plugins.ciq_audit_trail.extensions.python.monologue_end._90_audit_close_ticket import (
    AuditCloseTicketExtension,
)
from usr.plugins.ciq_audit_trail.helpers.ticket_store import TicketStore


@dataclass
class FakeLogItem:
    type: str
    heading: str
    content: str = ""
    kvps: dict | None = None
    timestamp: int = 0


@dataclass
class FakeLog:
    logs: list[FakeLogItem] = field(default_factory=list)


@dataclass
class FakeContext:
    id: str
    project_name: str
    log: FakeLog = field(default_factory=FakeLog)
    project_root: str = ""


@dataclass
class FakeModel:
    name: str = "claude-3-5-sonnet"


@dataclass
class FakeConfig:
    profile: str = "developer"
    chat_model: FakeModel = field(default_factory=FakeModel)


class FakeAgent:
    DATA_NAME_SUPERIOR = Agent.DATA_NAME_SUPERIOR

    def __init__(self, context: FakeContext, plugin_config: dict, superior=None):
        self.context = context
        self.config = FakeConfig()
        self._plugin_config = plugin_config
        self.data = {}
        if superior is not None:
            self.data[self.DATA_NAME_SUPERIOR] = superior

    def get_data(self, key: str, default=None):
        return self.data.get(key, default)


@dataclass
class FakeUserMessage:
    message: str


@pytest.mark.asyncio
async def test_open_and_close_extensions_create_and_complete_ticket() -> None:
    with tempfile.TemporaryDirectory() as project_root:
        context = FakeContext(id="ctx-1", project_name="demo", project_root=project_root)
        plugin_config = {
            "enabled": True,
            "summary_max_chars": 500,
            "auto_tags": ["sprint-1"],
            "cost_log_fetch_count": 100,
            "default_cost_model": "claude-3-5-sonnet",
            "stale_timeout_minutes": 10,
            "retention_days": 0,
        }
        superior_context = FakeContext(id="ctx-0", project_name="demo", project_root=project_root)
        superior = FakeAgent(superior_context, plugin_config)
        superior.loop_data = LoopData()
        superior.loop_data.params_persistent["audit_ticket_id"] = "parent-ticket"

        agent = FakeAgent(context, plugin_config, superior=superior)
        loop_data = LoopData(user_message=FakeUserMessage("Build the plugin"))

        await AuditOpenTicketExtension(agent=agent).execute(loop_data=loop_data)

        ticket_id = loop_data.params_persistent["audit_ticket_id"]
        store = TicketStore(agent)
        opened = store.get(ticket_id)
        assert opened is not None
        assert opened["status"] == "RUNNING"
        assert opened["parent_id"] == "parent-ticket"

        context.log.logs.append(
            FakeLogItem(
                type="tool",
                heading="apply_patch",
                kvps={"usage": {"prompt_tokens": 150, "completion_tokens": 40, "total_cost": 0.002}},
                timestamp=opened["started_at"] + 1,
            )
        )

        loop_data.last_response = "Plugin scaffolded successfully"
        await AuditCloseTicketExtension(agent=agent).execute(loop_data=loop_data)

        closed = store.get(ticket_id)
        assert closed is not None
        assert closed["status"] == "COMPLETED"
        assert closed["output_summary"] == "Plugin scaffolded successfully"
        assert closed["tool_calls"] != "[]"


def test_cleanup_extension_marks_stale_running_tickets() -> None:
    with tempfile.TemporaryDirectory() as project_root:
        context = FakeContext(id="ctx-1", project_name="demo", project_root=project_root)
        plugin_config = {
            "enabled": True,
            "summary_max_chars": 500,
            "auto_tags": [],
            "cost_log_fetch_count": 100,
            "default_cost_model": "claude-3-5-sonnet",
            "stale_timeout_minutes": 0,
            "retention_days": 0,
        }
        agent = FakeAgent(context, plugin_config)
        store = TicketStore(agent)
        store.create(
            {
                "id": "stale-ticket",
                "project": "demo",
                "agent_profile": "developer",
                "context_id": "ctx-1",
                "parent_id": None,
                "status": "RUNNING",
                "input_summary": "Open ticket",
                "started_at": 1,
                "tags": [],
            }
        )

        AuditCleanupStaleTicketsExtension(agent=agent).execute()
        updated = store.get("stale-ticket")
        assert updated is not None
        assert updated["status"] == "TIMEOUT"
