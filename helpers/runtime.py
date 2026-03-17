from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent import Agent


PLUGIN_NAME = "ciq_audit_trail"


@dataclass(frozen=True)
class ProjectInfo:
    name: str
    root: Path


def get_plugin_config(agent: object | None) -> dict:
    try:
        from helpers import plugins

        config = plugins.get_plugin_config(PLUGIN_NAME, agent=agent)
        return config if isinstance(config, dict) else {}
    except Exception:
        return getattr(agent, "_plugin_config", {}) if agent is not None else {}


def resolve_project_name(agent: object | None) -> str:
    if agent is None:
        return ""

    try:
        from helpers import projects

        if hasattr(agent, "context"):
            name = projects.get_context_project_name(agent.context)
            if isinstance(name, str) and name:
                return name
    except Exception:
        pass

    context = getattr(agent, "context", None)
    name = getattr(context, "project_name", "")
    return name if isinstance(name, str) else ""


def resolve_project_root(agent: object | None, project_name: str) -> Path:
    if project_name:
        try:
            from helpers import projects

            return Path(projects.get_project_folder(project_name))
        except Exception:
            pass

    context = getattr(agent, "context", None)
    for attr_name in ("project_root", "root_path", "work_dir"):
        value = getattr(context, attr_name, None)
        if isinstance(value, str) and value:
            return Path(value)
        if isinstance(value, Path):
            return value

    return Path.cwd()


def resolve_project_info(agent: object | None) -> ProjectInfo:
    project_name = resolve_project_name(agent)
    return ProjectInfo(name=project_name, root=resolve_project_root(agent, project_name))


def resolve_context_id(agent: object | None) -> str:
    context = getattr(agent, "context", None)
    value = getattr(context, "id", "")
    return value if isinstance(value, str) else ""


def resolve_agent_profile(agent: object | None) -> str:
    config = getattr(agent, "config", None)
    for attr_name in ("profile", "agent_profile"):
        value = getattr(config, attr_name, None)
        if isinstance(value, str) and value:
            return value
    return ""


def resolve_chat_model_name(agent: object | None) -> str:
    config = getattr(agent, "config", None)
    chat_model = getattr(config, "chat_model", None)
    value = getattr(chat_model, "name", "")
    return value if isinstance(value, str) else ""


def extract_user_message_text(user_message: object | None) -> str:
    if user_message is None:
        return ""

    if isinstance(user_message, str):
        return user_message

    message = getattr(user_message, "message", None)
    if isinstance(message, str):
        return message

    output_text = getattr(user_message, "output_text", None)
    if callable(output_text):
        try:
            rendered = output_text()
            return rendered if isinstance(rendered, str) else str(rendered)
        except Exception:
            return ""

    return str(user_message)


def resolve_parent_ticket_id(agent: object | None) -> str | None:
    if agent is None:
        return None

    superior_key = getattr(agent.__class__, "DATA_NAME_SUPERIOR", "_superior")
    get_data = getattr(agent, "get_data", None)
    superior = get_data(superior_key) if callable(get_data) else getattr(agent, "data", {}).get(superior_key)
    loop_data = getattr(superior, "loop_data", None)
    params_persistent = getattr(loop_data, "params_persistent", None)
    if isinstance(params_persistent, dict):
        value = params_persistent.get("audit_ticket_id")
        if isinstance(value, str) and value:
            return value
    return None


def collect_tool_calls(agent: object | None, started_at: int) -> list[dict[str, object]]:
    context = getattr(agent, "context", None)
    log = getattr(context, "log", None)
    items = getattr(log, "logs", None)
    if not isinstance(items, list):
        return []

    tool_calls: list[dict[str, object]] = []
    for item in items:
        item_type = getattr(item, "type", "")
        timestamp = getattr(item, "timestamp", None)
        if item_type not in {"tool", "subagent"}:
            continue
        if isinstance(timestamp, (float, int)) and int(timestamp) < started_at:
            continue
        tool_calls.append(
            {
                "type": item_type,
                "heading": getattr(item, "heading", ""),
                "content": getattr(item, "content", ""),
                "kvps": getattr(item, "kvps", None) or {},
                "timestamp": int(timestamp) if isinstance(timestamp, (float, int)) else None,
            }
        )
    return tool_calls
