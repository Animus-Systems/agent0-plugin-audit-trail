from __future__ import annotations

import json
from pathlib import Path

from usr.plugins.ciq_audit_trail.helpers.ticket_store import TicketCreate, TicketStore


def test_ticket_store_create_get_update_list_export_and_delete(tmp_path: Path) -> None:
    store = TicketStore(db_path=tmp_path / "audit.db")
    store.create(
        TicketCreate(
            id="ticket-1",
            project="demo",
            agent_profile="developer",
            context_id="ctx-1",
            parent_id=None,
            status="RUNNING",
            input_summary="Build plugin",
            started_at=100,
            tags=["sprint-1"],
        )
    )

    record = store.get("ticket-1")
    assert record is not None
    assert record["status"] == "RUNNING"

    store.update(
        "ticket-1",
        {
            "status": "COMPLETED",
            "output_summary": "Plugin built",
            "tool_calls": json.dumps([{"type": "tool", "heading": "patch"}]),
            "tokens_in": 25,
            "tokens_out": 10,
            "cost_usd": 0.0005,
            "ended_at": 140,
            "duration_s": 40.0,
        },
    )
    updated = store.get("ticket-1")
    assert updated is not None
    assert updated["status"] == "COMPLETED"
    assert updated["duration_s"] == 40.0

    listed = store.list({"project": "demo"}, limit=10, offset=0)
    assert listed["total"] == 1
    assert listed["tickets"][0]["id"] == "ticket-1"

    summary = store.get_summary("demo")
    assert summary["total_tasks"] == 1
    assert summary["total_cost_usd"] == 0.0005

    csv_path = store.export_csv("demo", tmp_path / "audit.csv")
    json_path = store.export_json("demo", tmp_path / "audit.json")
    assert csv_path.exists()
    assert json_path.exists()

    assert store.delete_ticket("ticket-1") is True
    assert store.get("ticket-1") is None


def test_ticket_store_cleanup_marks_stale_running(tmp_path: Path) -> None:
    store = TicketStore(db_path=tmp_path / "audit.db")
    store.create(
        TicketCreate(
            id="ticket-2",
            project="demo",
            agent_profile="developer",
            context_id="ctx-2",
            parent_id=None,
            status="RUNNING",
            input_summary="Investigate logs",
            started_at=1,
            tags=[],
        )
    )

    updated = store.cleanup_stale_running(timeout_seconds=1)
    assert updated == 1
    record = store.get("ticket-2")
    assert record is not None
    assert record["status"] == "TIMEOUT"
