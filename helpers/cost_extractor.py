from __future__ import annotations

from dataclasses import dataclass
import json
import re
from pathlib import Path
from typing import Iterable

from usr.plugins.ciq_audit_trail.helpers.runtime import resolve_chat_model_name, extract_user_message_text


TOKEN_FIELD_PATTERNS: dict[str, tuple[str, ...]] = {
    "prompt_tokens": ("prompt_tokens", "input_tokens", "promptTokens", "inputTokens"),
    "completion_tokens": (
        "completion_tokens",
        "output_tokens",
        "completionTokens",
        "outputTokens",
    ),
    "cost_usd": ("cost_usd", "response_cost", "total_cost", "cost"),
}


JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


@dataclass(frozen=True)
class CostBreakdown:
    prompt_tokens: int | None
    completion_tokens: int | None
    cost_usd: float | None
    model_name: str
    estimated: bool


def _default_cost_file() -> Path:
    return Path(__file__).resolve().parents[1] / "default_cost_models.json"


def _load_cost_models() -> dict[str, dict[str, object]]:
    raw = json.loads(_default_cost_file().read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def _normalize_model_name(model_name: str) -> str:
    return model_name.strip().lower()


def _resolve_pricing(model_name: str, fallback_model: str) -> tuple[str, dict[str, object]] | tuple[None, None]:
    models = _load_cost_models()
    wanted = _normalize_model_name(model_name or fallback_model)

    for key, value in models.items():
        aliases = value.get("aliases", [])
        candidate_names = [key, *[str(alias) for alias in aliases if isinstance(alias, str)]]
        normalized = {_normalize_model_name(item) for item in candidate_names}
        if wanted in normalized:
            return key, value

    return None, None


def _extract_from_mapping(mapping: dict[object, object], bucket: dict[str, float | int]) -> None:
    for raw_key, raw_value in mapping.items():
        key = str(raw_key)
        if isinstance(raw_value, dict):
            _extract_from_mapping(raw_value, bucket)
            continue
        if raw_value is None:
            continue

        for field_name, variants in TOKEN_FIELD_PATTERNS.items():
            if key not in variants:
                continue

            if field_name == "cost_usd":
                if isinstance(raw_value, (float, int)):
                    bucket[field_name] = float(raw_value)
                elif isinstance(raw_value, str):
                    try:
                        bucket[field_name] = float(raw_value)
                    except ValueError:
                        pass
            else:
                if isinstance(raw_value, bool):
                    continue
                if isinstance(raw_value, int):
                    bucket[field_name] = raw_value
                elif isinstance(raw_value, float):
                    bucket[field_name] = int(raw_value)
                elif isinstance(raw_value, str):
                    try:
                        bucket[field_name] = int(float(raw_value))
                    except ValueError:
                        pass


def _extract_from_text(text: str, bucket: dict[str, float | int]) -> None:
    if not text:
        return
    stripped = text.strip()
    match = JSON_OBJECT_RE.search(stripped)
    if not match:
        return
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return
    if isinstance(data, dict):
        _extract_from_mapping(data, bucket)


def _iter_log_items(agent: object | None, fetch_count: int) -> Iterable[object]:
    context = getattr(agent, "context", None)
    log = getattr(context, "log", None)
    logs = getattr(log, "logs", None)
    if not isinstance(logs, list):
        return []
    return reversed(logs[-fetch_count:])


def _scan_logs(agent: object | None, fetch_count: int) -> dict[str, float | int]:
    bucket: dict[str, float | int] = {}
    for item in _iter_log_items(agent, fetch_count):
        kvps = getattr(item, "kvps", None)
        if isinstance(kvps, dict):
            _extract_from_mapping(kvps, bucket)
        content = getattr(item, "content", None)
        if isinstance(content, str):
            _extract_from_text(content, bucket)
        heading = getattr(item, "heading", None)
        if isinstance(heading, str):
            _extract_from_text(heading, bucket)
    return bucket


def _approximate_tokens(text: str) -> int:
    try:
        from helpers import tokens

        return int(tokens.approximate_tokens(text))
    except Exception:
        return max(1, len(text) // 4) if text else 0


def _estimate_cost(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    model_name: str,
    fallback_model: str,
) -> tuple[float | None, str]:
    pricing_key, pricing = _resolve_pricing(model_name, fallback_model)
    if pricing_key is None or pricing is None:
        return None, model_name or fallback_model
    if prompt_tokens is None and completion_tokens is None:
        return None, pricing_key

    input_rate = float(pricing["input_per_1m"])
    output_rate = float(pricing["output_per_1m"])
    prompt_cost = ((prompt_tokens or 0) / 1_000_000) * input_rate
    completion_cost = ((completion_tokens or 0) / 1_000_000) * output_rate
    return round(prompt_cost + completion_cost, 8), pricing_key


async def extract_cost(agent: object | None, loop_data: object, cfg: dict | None) -> CostBreakdown:
    config = cfg or {}
    fetch_count_raw = config.get("cost_log_fetch_count", 100)
    fallback_model = str(config.get("default_cost_model", "claude-3-5-sonnet"))
    fetch_count = int(fetch_count_raw) if isinstance(fetch_count_raw, (int, float, str)) else 100

    scanned = _scan_logs(agent, fetch_count)
    prompt_tokens = int(scanned["prompt_tokens"]) if "prompt_tokens" in scanned else None
    completion_tokens = int(scanned["completion_tokens"]) if "completion_tokens" in scanned else None
    cost_usd = float(scanned["cost_usd"]) if "cost_usd" in scanned else None
    model_name = resolve_chat_model_name(agent)
    estimated = False

    if prompt_tokens is None:
        prompt_tokens = _approximate_tokens(extract_user_message_text(getattr(loop_data, "user_message", None)))
        estimated = True

    if completion_tokens is None:
        completion_tokens = _approximate_tokens(str(getattr(loop_data, "last_response", "") or ""))
        estimated = True

    if cost_usd is None:
        cost_usd, resolved_model = _estimate_cost(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            model_name=model_name,
            fallback_model=fallback_model,
        )
        model_name = resolved_model
        estimated = True

    return CostBreakdown(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cost_usd=cost_usd,
        model_name=model_name,
        estimated=estimated,
    )
