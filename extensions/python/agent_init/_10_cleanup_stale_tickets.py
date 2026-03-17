from __future__ import annotations

from helpers.extension import Extension

from usr.plugins.ciq_audit_trail.helpers.runtime import get_plugin_config
from usr.plugins.ciq_audit_trail.helpers.ticket_store import TicketStore


class AuditCleanupStaleTicketsExtension(Extension):
    def execute(self, **kwargs) -> None:
        cfg = get_plugin_config(self.agent)
        if not bool(cfg.get("enabled", True)):
            return

        store = TicketStore(self.agent)
        timeout_minutes = int(cfg.get("stale_timeout_minutes", 10))
        retention_days = int(cfg.get("retention_days", 0))
        store.cleanup_stale_running(timeout_seconds=timeout_minutes * 60)
        store.prune_old_tickets(retention_days=retention_days)
