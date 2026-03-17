# ciq_audit_trail

`ciq_audit_trail` is an Agent Zero plugin that adds a structured per-project audit trail for tasks.

It creates a ticket when a task starts, closes it when the monologue finishes, stores records in `.a0proj/audit.db`, and exposes a dashboard for filtering, inspecting, and exporting task history.

## Included

- `plugin.yaml` and `default_config.yaml`
- Python lifecycle extensions for open, close, and stale-ticket cleanup
- SQLite-backed ticket store
- Best-effort token and cost extraction with pricing fallbacks
- Plugin API handler at `/api/plugins/ciq_audit_trail/audit_api`
- WebUI modal dashboard and sidebar entry
- Local unit tests for the store, summariser, extractor, and extensions

## Current Runtime Notes

- The PDF spec referenced an `agent_created` hook. The current Agent Zero development branch does not expose that lifecycle point directly, so parent-child links are derived from the superior/subordinate relationship when available.
- Current Agent Zero plugin API handlers are exposed as `/api/plugins/<plugin_name>/<handler_name>`, so this plugin uses `/api/plugins/ciq_audit_trail/audit_api`.
- Ticket IDs are stored on `loop_data.params_persistent`, which survives the full monologue, instead of the older `plugin_data` pattern from the spec.

## Settings

- `enabled`
- `summary_max_chars`
- `auto_tags`
- `cost_log_fetch_count`
- `default_cost_model`
- `retention_days`
- `show_sidebar_panel`
- `stale_timeout_minutes`

## Test

```bash
pytest
```
