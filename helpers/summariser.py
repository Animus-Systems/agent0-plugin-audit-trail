from __future__ import annotations


def summarise(value: object | None, max_chars: int) -> str:
    if value is None:
        return ""

    text = str(value).strip()
    if not text:
        return ""

    if max_chars <= 3:
        return text[:max_chars]

    if len(text) <= max_chars:
        return text

    cutoff = max_chars - 3
    candidate = text[:cutoff].rstrip()
    boundary = max(candidate.rfind(" "), candidate.rfind("\n"), candidate.rfind("\t"))
    if boundary >= int(cutoff * 0.6):
        candidate = candidate[:boundary].rstrip()

    if not candidate:
        candidate = text[:cutoff].rstrip()

    return f"{candidate}..."
