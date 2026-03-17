from __future__ import annotations

import json
import time

from helpers.extension import Extension

from usr.plugins.ciq_audit_trail.helpers.cost_extractor import extract_cost
from usr.plugins.ciq_audit_trail.helpers.runtime import collect_tool_calls, get_plugin_config
from usr.plugins.ciq_audit_trail.helpers.summariser import summarise
from usr.plugins.ciq_audit_trail.helpers.ticket_store import TicketStore, TicketUpdate


class AuditCloseTicketExtension(Extension):
    async def execute(self, loop_data, **kwargs) -> None:
        cfg = get_plugin_config(self.agent)
        if not bool(cfg.get("enabled", True)):
            return

        params_persistent = getattr(loop_data, "params_persistent", None)
        if not isinstance(params_persistent, dict):
            return

        ticket_id = params_persistent.get("audit_ticket_id")
        if not isinstance(ticket_id, str) or not ticket_id:
            return

        store = TicketStore(self.agent)
        ticket = store.get(ticket_id)
        if ticket is None:
            return

        costs = await extract_cost(self.agent, loop_data, cfg)
        now = int(time.time())
        summary_max_chars = int(cfg.get("summary_max_chars", 500))
        last_response = str(getattr(loop_data, "last_response", "") or "")
        status = "COMPLETED" if last_response else "FAILED"
        tool_calls = collect_tool_calls(self.agent, ticket["started_at"])

        update = TicketUpdate(
            status=status,
            output_summary=summarise(last_response, summary_max_chars),
            tool_calls=json.dumps(tool_calls),
            tokens_in=costs.prompt_tokens,
            tokens_out=costs.completion_tokens,
            cost_usd=costs.cost_usd,
            ended_at=now,
            duration_s=float(max(0, now - ticket["started_at"])),
        )
        store.update(ticket_id, update)
        params_persistent.pop("audit_ticket_id", None)
