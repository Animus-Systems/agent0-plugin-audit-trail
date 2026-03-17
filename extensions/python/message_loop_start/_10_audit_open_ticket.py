from __future__ import annotations

import time
import uuid

from helpers.extension import Extension

from usr.plugins.ciq_audit_trail.helpers.runtime import (
    extract_user_message_text,
    get_plugin_config,
    resolve_agent_profile,
    resolve_context_id,
    resolve_parent_ticket_id,
    resolve_project_info,
)
from usr.plugins.ciq_audit_trail.helpers.summariser import summarise
from usr.plugins.ciq_audit_trail.helpers.ticket_store import TicketStore, TicketCreate


class AuditOpenTicketExtension(Extension):
    async def execute(self, loop_data, **kwargs) -> None:
        cfg = get_plugin_config(self.agent)
        if not bool(cfg.get("enabled", True)):
            return

        params_persistent = getattr(loop_data, "params_persistent", None)
        if not isinstance(params_persistent, dict):
            return
        if params_persistent.get("audit_ticket_id"):
            return

        project = resolve_project_info(self.agent)
        summary_max_chars = int(cfg.get("summary_max_chars", 500))
        ticket_id = str(uuid.uuid4())
        params_persistent["audit_ticket_id"] = ticket_id

        payload = TicketCreate(
            id=ticket_id,
            project=project.name or "default",
            agent_profile=resolve_agent_profile(self.agent),
            context_id=resolve_context_id(self.agent),
            parent_id=resolve_parent_ticket_id(self.agent),
            status="RUNNING",
            input_summary=summarise(
                extract_user_message_text(getattr(loop_data, "user_message", None)),
                summary_max_chars,
            ),
            started_at=int(time.time()),
            tags=list(cfg.get("auto_tags", [])) if isinstance(cfg.get("auto_tags", []), list) else [],
        )
        TicketStore(self.agent).create(payload)
