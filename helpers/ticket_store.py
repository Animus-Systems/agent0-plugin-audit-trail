from __future__ import annotations

import csv
import json
import sqlite3
import time
from pathlib import Path
from typing import Iterable, TypedDict, NotRequired

from usr.plugins.ciq_audit_trail.helpers.runtime import resolve_project_info


class TicketRecord(TypedDict):
    id: str
    project: str
    agent_profile: str
    context_id: str
    parent_id: str | None
    status: str
    input_summary: str
    output_summary: str
    tool_calls: str
    tokens_in: int | None
    tokens_out: int | None
    cost_usd: float | None
    started_at: int
    ended_at: int | None
    duration_s: float | None
    tags: str


class TicketUpdate(TypedDict, total=False):
    parent_id: str | None
    status: str
    input_summary: str
    output_summary: str
    tool_calls: str
    tokens_in: int | None
    tokens_out: int | None
    cost_usd: float | None
    ended_at: int | None
    duration_s: float | None
    tags: str


class TicketFilters(TypedDict, total=False):
    project: str
    status: str
    agent_profile: str
    tag: str
    query: str
    date_from: int
    date_to: int


class TicketListResult(TypedDict):
    tickets: list[TicketRecord]
    total: int


class SummaryResult(TypedDict):
    total_tasks: int
    total_cost_usd: float
    avg_duration_s: float
    daily_costs: list[dict[str, object]]
    weekly_costs: list[dict[str, object]]
    monthly_costs: list[dict[str, object]]


class TicketCreate(TypedDict):
    id: str
    project: str
    agent_profile: str
    context_id: str
    parent_id: str | None
    status: str
    input_summary: str
    started_at: int
    tags: list[str]
    output_summary: NotRequired[str]
    tool_calls: NotRequired[list[dict[str, object]]]
    tokens_in: NotRequired[int | None]
    tokens_out: NotRequired[int | None]
    cost_usd: NotRequired[float | None]
    ended_at: NotRequired[int | None]
    duration_s: NotRequired[float | None]


ALLOWED_UPDATE_KEYS = {
    "parent_id",
    "status",
    "input_summary",
    "output_summary",
    "tool_calls",
    "tokens_in",
    "tokens_out",
    "cost_usd",
    "ended_at",
    "duration_s",
    "tags",
}


class TicketStore:
    def __init__(
        self,
        agent: object | None = None,
        *,
        db_path: str | Path | None = None,
        project_name: str | None = None,
        project_root: str | Path | None = None,
    ) -> None:
        self.agent = agent
        if db_path is not None:
            self.db_path = Path(db_path)
        else:
            info = resolve_project_info(agent)
            effective_name = project_name or info.name or "default"
            effective_root = Path(project_root) if project_root is not None else info.root
            self.db_path = effective_root / ".a0proj" / "audit.db"
            self._project_name = effective_name
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY,
                    project TEXT NOT NULL,
                    agent_profile TEXT NOT NULL,
                    context_id TEXT NOT NULL,
                    parent_id TEXT NULL,
                    status TEXT NOT NULL,
                    input_summary TEXT NOT NULL DEFAULT '',
                    output_summary TEXT NOT NULL DEFAULT '',
                    tool_calls TEXT NOT NULL DEFAULT '[]',
                    tokens_in INTEGER NULL,
                    tokens_out INTEGER NULL,
                    cost_usd REAL NULL,
                    started_at INTEGER NOT NULL,
                    ended_at INTEGER NULL,
                    duration_s REAL NULL,
                    tags TEXT NOT NULL DEFAULT '[]'
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tickets_project_started ON tickets(project, started_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tickets_status_started ON tickets(status, started_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tickets_context ON tickets(context_id)"
            )

    def _execute_write(self, sql: str, params: Iterable[object]) -> None:
        retries = 3
        for attempt in range(retries):
            try:
                with self._connect() as conn:
                    conn.execute(sql, tuple(params))
                    conn.commit()
                return
            except sqlite3.OperationalError:
                if attempt == retries - 1:
                    raise
                time.sleep(0.1)

    def _row_to_ticket(self, row: sqlite3.Row) -> TicketRecord:
        return TicketRecord(
            id=str(row["id"]),
            project=str(row["project"]),
            agent_profile=str(row["agent_profile"]),
            context_id=str(row["context_id"]),
            parent_id=row["parent_id"],
            status=str(row["status"]),
            input_summary=str(row["input_summary"] or ""),
            output_summary=str(row["output_summary"] or ""),
            tool_calls=str(row["tool_calls"] or "[]"),
            tokens_in=row["tokens_in"],
            tokens_out=row["tokens_out"],
            cost_usd=row["cost_usd"],
            started_at=int(row["started_at"]),
            ended_at=row["ended_at"],
            duration_s=row["duration_s"],
            tags=str(row["tags"] or "[]"),
        )

    def create(self, data: TicketCreate) -> None:
        payload = {
            "id": data["id"],
            "project": data["project"],
            "agent_profile": data["agent_profile"],
            "context_id": data["context_id"],
            "parent_id": data.get("parent_id"),
            "status": data["status"],
            "input_summary": data["input_summary"],
            "output_summary": data.get("output_summary", ""),
            "tool_calls": json.dumps(data.get("tool_calls", [])),
            "tokens_in": data.get("tokens_in"),
            "tokens_out": data.get("tokens_out"),
            "cost_usd": data.get("cost_usd"),
            "started_at": data["started_at"],
            "ended_at": data.get("ended_at"),
            "duration_s": data.get("duration_s"),
            "tags": json.dumps(data.get("tags", [])),
        }
        self._execute_write(
            """
            INSERT INTO tickets (
                id, project, agent_profile, context_id, parent_id, status,
                input_summary, output_summary, tool_calls, tokens_in, tokens_out,
                cost_usd, started_at, ended_at, duration_s, tags
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["id"],
                payload["project"],
                payload["agent_profile"],
                payload["context_id"],
                payload["parent_id"],
                payload["status"],
                payload["input_summary"],
                payload["output_summary"],
                payload["tool_calls"],
                payload["tokens_in"],
                payload["tokens_out"],
                payload["cost_usd"],
                payload["started_at"],
                payload["ended_at"],
                payload["duration_s"],
                payload["tags"],
            ),
        )

    def get(self, ticket_id: str) -> TicketRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        return self._row_to_ticket(row) if row is not None else None

    def update(self, ticket_id: str, fields: TicketUpdate) -> None:
        filtered = {key: value for key, value in fields.items() if key in ALLOWED_UPDATE_KEYS}
        if not filtered:
            return

        if "tool_calls" in filtered and not isinstance(filtered["tool_calls"], str):
            filtered["tool_calls"] = json.dumps(filtered["tool_calls"])  # type: ignore[assignment]
        if "tags" in filtered and not isinstance(filtered["tags"], str):
            filtered["tags"] = json.dumps(filtered["tags"])  # type: ignore[assignment]

        columns = ", ".join(f"{key} = ?" for key in filtered.keys())
        values = list(filtered.values()) + [ticket_id]
        self._execute_write(f"UPDATE tickets SET {columns} WHERE id = ?", values)

    def list(self, filters: TicketFilters | None = None, limit: int = 100, offset: int = 0) -> TicketListResult:
        active = filters or {}
        where = []
        params: list[object] = []

        if active.get("project"):
            where.append("project = ?")
            params.append(active["project"])
        if active.get("status"):
            where.append("status = ?")
            params.append(active["status"])
        if active.get("agent_profile"):
            where.append("agent_profile = ?")
            params.append(active["agent_profile"])
        if active.get("tag"):
            where.append("tags LIKE ?")
            params.append(f'%"{active["tag"]}"%')
        if active.get("query"):
            where.append("(input_summary LIKE ? OR output_summary LIKE ?)")
            query = f'%{active["query"]}%'
            params.extend([query, query])
        if active.get("date_from") is not None:
            where.append("started_at >= ?")
            params.append(int(active["date_from"]))
        if active.get("date_to") is not None:
            where.append("started_at <= ?")
            params.append(int(active["date_to"]))

        where_sql = f"WHERE {' AND '.join(where)}" if where else ""

        with self._connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM tickets {where_sql}",
                tuple(params),
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT *
                FROM tickets
                {where_sql}
                ORDER BY started_at DESC
                LIMIT ? OFFSET ?
                """,
                (*params, int(limit), int(offset)),
            ).fetchall()

        total = int(total_row["total"]) if total_row is not None else 0
        return TicketListResult(
            tickets=[self._row_to_ticket(row) for row in rows],
            total=total,
        )

    def get_summary(self, project: str | None = None) -> SummaryResult:
        params: list[object] = []
        where_sql = ""
        if project:
            where_sql = "WHERE project = ?"
            params.append(project)

        with self._connect() as conn:
            row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_tasks,
                    COALESCE(SUM(cost_usd), 0) AS total_cost_usd,
                    COALESCE(AVG(duration_s), 0) AS avg_duration_s
                FROM tickets
                {where_sql}
                """,
                tuple(params),
            ).fetchone()
            daily_rows = conn.execute(
                f"""
                SELECT
                    DATE(started_at, 'unixepoch') AS period,
                    agent_profile,
                    COALESCE(SUM(cost_usd), 0) AS total_cost_usd,
                    COUNT(*) AS task_count
                FROM tickets
                {where_sql}
                GROUP BY DATE(started_at, 'unixepoch'), agent_profile
                ORDER BY period DESC
                LIMIT 300
                """,
                tuple(params),
            ).fetchall()
            weekly_rows = conn.execute(
                f"""
                SELECT
                    STRFTIME('%Y-W%W', started_at, 'unixepoch') AS period,
                    agent_profile,
                    COALESCE(SUM(cost_usd), 0) AS total_cost_usd,
                    COUNT(*) AS task_count
                FROM tickets
                {where_sql}
                GROUP BY STRFTIME('%Y-W%W', started_at, 'unixepoch'), agent_profile
                ORDER BY period DESC
                LIMIT 100
                """,
                tuple(params),
            ).fetchall()
            monthly_rows = conn.execute(
                f"""
                SELECT
                    STRFTIME('%Y-%m', started_at, 'unixepoch') AS period,
                    agent_profile,
                    COALESCE(SUM(cost_usd), 0) AS total_cost_usd,
                    COUNT(*) AS task_count
                FROM tickets
                {where_sql}
                GROUP BY STRFTIME('%Y-%m', started_at, 'unixepoch'), agent_profile
                ORDER BY period DESC
                LIMIT 60
                """,
                tuple(params),
            ).fetchall()

        def _format_rows(rows):
            return [
                {
                    "period": str(item["period"]),
                    "agent_profile": str(item["agent_profile"]),
                    "total_cost_usd": float(item["total_cost_usd"] or 0),
                    "task_count": int(item["task_count"] or 0),
                }
                for item in rows
            ]

        return SummaryResult(
            total_tasks=int(row["total_tasks"] or 0) if row is not None else 0,
            total_cost_usd=float(row["total_cost_usd"] or 0) if row is not None else 0.0,
            avg_duration_s=float(row["avg_duration_s"] or 0) if row is not None else 0.0,
            daily_costs=_format_rows(daily_rows),
            weekly_costs=_format_rows(weekly_rows),
            monthly_costs=_format_rows(monthly_rows),
        )

    def export_csv(self, project: str | None, file_path: str | Path) -> Path:
        path = Path(file_path)
        records = self.list(TicketFilters(project=project) if project else None, limit=100000, offset=0)["tickets"]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(TicketRecord.__annotations__.keys()))
            writer.writeheader()
            for record in records:
                writer.writerow(record)
        return path

    def export_json(self, project: str | None, file_path: str | Path) -> Path:
        path = Path(file_path)
        records = self.list(TicketFilters(project=project) if project else None, limit=100000, offset=0)["tickets"]
        path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        return path

    def delete_ticket(self, ticket_id: str) -> bool:
        ticket = self.get(ticket_id)
        if ticket is None or ticket["status"] == "RUNNING":
            return False
        self._execute_write("DELETE FROM tickets WHERE id = ?", (ticket_id,))
        return True

    def cleanup_stale_running(self, timeout_seconds: int) -> int:
        threshold = int(time.time()) - timeout_seconds
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, started_at
                FROM tickets
                WHERE status = 'RUNNING' AND started_at <= ?
                """,
                (threshold,),
            ).fetchall()

        updated = 0
        for row in rows:
            started_at = int(row["started_at"])
            ended_at = max(int(time.time()), started_at)
            self.update(
                str(row["id"]),
                TicketUpdate(
                    status="TIMEOUT",
                    ended_at=ended_at,
                    duration_s=float(max(0, ended_at - started_at)),
                ),
            )
            updated += 1
        return updated

    def prune_old_tickets(self, retention_days: int) -> int:
        if retention_days <= 0:
            return 0
        threshold = int(time.time()) - (retention_days * 86400)
        with self._connect() as conn:
            before = conn.execute("SELECT COUNT(*) AS total FROM tickets").fetchone()
            conn.execute("DELETE FROM tickets WHERE started_at < ?", (threshold,))
            conn.commit()
            after = conn.execute("SELECT COUNT(*) AS total FROM tickets").fetchone()
        before_total = int(before["total"]) if before is not None else 0
        after_total = int(after["total"]) if after is not None else 0
        return max(0, before_total - after_total)
