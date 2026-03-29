from __future__ import annotations

import tempfile
from pathlib import Path

from flask import send_file
from helpers.api import ApiHandler, Request, Response

from usr.plugins.ciq_audit_trail.helpers.runtime import ProjectInfo, resolve_project_info
from usr.plugins.ciq_audit_trail.helpers.ticket_store import TicketFilters, TicketStore


def _resolve_project_from_context(context: object | None) -> ProjectInfo | None:
    """Try to resolve project info directly from the context when agent0 is unavailable."""
    if context is None:
        return None

    # Try context.project_name + helpers.projects
    for attr in ("project_name", "project"):
        name = getattr(context, attr, None)
        if isinstance(name, str) and name:
            try:
                from helpers import projects
                root = Path(projects.get_project_folder(name))
                return ProjectInfo(name=name, root=root)
            except Exception:
                pass

    # Try context.project_root / work_dir directly
    for attr in ("project_root", "root_path", "work_dir"):
        value = getattr(context, attr, None)
        if isinstance(value, (str, Path)) and str(value):
            root = Path(value)
            return ProjectInfo(name=root.name, root=root)

    return None


class AuditApi(ApiHandler):
    async def process(self, input: dict, request: Request) -> dict | Response:
        action = str(input.get("action", "list_tickets"))
        context_id = str(input.get("context", "") or input.get("context_id", ""))
        context = self.use_context(context_id) if context_id else None
        agent = getattr(context, "agent0", None) if context is not None else None
        project_info = resolve_project_info(agent)

        # Fallback: resolve from the context directly when agent0 is unavailable
        if not project_info.name and context is not None:
            ctx_info = _resolve_project_from_context(context)
            if ctx_info is not None:
                project_info = ctx_info

        resolved_project = str(input.get("project", "") or project_info.name or "default")
        store = TicketStore(
            agent,
            project_name=resolved_project,
            project_root=project_info.root,
        )

        if action == "list_tickets":
            return {**self._list_tickets(store, input), "project_name": resolved_project}
        if action == "get_ticket":
            return self._get_ticket(store, input)
        if action == "get_summary":
            return {**self._get_summary(store, input), "project_name": resolved_project}
        if action == "export":
            return self._export(store, input)
        if action == "delete_ticket":
            return self._delete_ticket(store, input)

        return Response(status=400, response=f"Unknown action: {action}")

    def _list_tickets(self, store: TicketStore, input: dict) -> dict:
        filters = input.get("filters", {})
        active_filters = TicketFilters()
        if isinstance(filters, dict):
            for key in ("project", "status", "agent_profile", "tag", "query"):
                value = filters.get(key)
                if isinstance(value, str) and value:
                    active_filters[key] = value  # type: ignore[index]
            for key in ("date_from", "date_to"):
                value = filters.get(key)
                if isinstance(value, (int, float)):
                    active_filters[key] = int(value)  # type: ignore[index]

        limit = int(input.get("limit", 100))
        offset = int(input.get("offset", 0))
        result = store.list(active_filters or None, limit=limit, offset=offset)
        return {"success": True, **result}

    def _get_ticket(self, store: TicketStore, input: dict) -> dict | Response:
        ticket_id = str(input.get("ticket_id", ""))
        if not ticket_id:
            return Response(status=400, response="Missing ticket_id")
        ticket = store.get(ticket_id)
        if ticket is None:
            return Response(status=404, response="Ticket not found")
        return {"success": True, "ticket": ticket}

    def _get_summary(self, store: TicketStore, input: dict) -> dict:
        project = str(input.get("project", ""))
        return {"success": True, **store.get_summary(project or None)}

    def _export(self, store: TicketStore, input: dict) -> Response:
        project = str(input.get("project", "")) or None
        export_format = str(input.get("format", "csv")).lower()
        suffix = ".json" if export_format == "json" else ".csv"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            export_path = Path(handle.name)

        if export_format == "json":
            store.export_json(project, export_path)
            mimetype = "application/json"
        else:
            store.export_csv(project, export_path)
            mimetype = "text/csv"

        download_name = f"audit-trail{suffix}"
        return send_file(export_path, as_attachment=True, download_name=download_name, mimetype=mimetype)

    def _delete_ticket(self, store: TicketStore, input: dict) -> dict | Response:
        ticket_id = str(input.get("ticket_id", ""))
        if not ticket_id:
            return Response(status=400, response="Missing ticket_id")
        deleted = store.delete_ticket(ticket_id)
        if not deleted:
            return Response(status=409, response="Only completed, failed, or timeout tickets can be deleted")
        return {"success": True}
