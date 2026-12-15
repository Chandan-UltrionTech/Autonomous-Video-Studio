"""Deterministic, non-inventive display title and project name derivation."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .contracts import Error

_WHITESPACE = re.compile(r"\s+")


def sanitize_name(raw: str, *, max_len: int = 160, field_label: str = "name") -> str:
    """Normalize whitespace and reject blank or control-character strings."""
    cleaned = _WHITESPACE.sub(" ", raw).strip()
    if not cleaned or any(ord(ch) < 32 for ch in cleaned):
        raise Error("INVALID_NAME", f"Enter a valid {field_label} without control characters.", 422)
    return cleaned[:max_len].strip()


def provisional_title(prefix: str, created_at: str | None = None) -> str:
    """Deterministic fallback title using the creation date without inventing a topic."""
    dt: datetime | None = None
    if created_at:
        try:
            dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError:
            dt = None
    if dt is None:
        dt = datetime.now(timezone.utc)
    return f"{prefix} — {dt.strftime('%b')} {dt.day}"


def _truncate_phrase(text: str, limit: int) -> str:
    cleaned = _WHITESPACE.sub(" ", text).strip()
    if len(cleaned) <= limit:
        return cleaned
    clipped = cleaned[:limit].rsplit(" ", 1)[0].strip()
    return clipped or cleaned[:limit]


def derive_display_title(
    *,
    explicit_title: str | None = None,
    topic: str | None = None,
    brief: str | None = None,
    created_at: str | None = None,
) -> tuple[str, bool]:
    """Return (display_title, is_manual) from explicit input, topic, brief, or provisional date."""
    if explicit_title and explicit_title.strip():
        return sanitize_name(explicit_title, max_len=200, field_label="video title"), True
    if topic and topic.strip() and topic.strip().lower() != "untitled video":
        return _truncate_phrase(topic, 200), False
    if brief and brief.strip():
        first_line = next((line.strip() for line in brief.splitlines() if line.strip()), "")
        if first_line and first_line.lower() != "untitled video":
            return _truncate_phrase(first_line, 120), False
    return provisional_title("New video", created_at), False


def derive_project_name(
    *,
    explicit_name: str | None = None,
    topic: str | None = None,
    brief: str | None = None,
    created_at: str | None = None,
) -> tuple[str, bool]:
    """Return (project_name, is_manual) without ever falling back to 'Untitled video'."""
    if explicit_name and explicit_name.strip():
        return sanitize_name(explicit_name, max_len=160, field_label="project name"), True
    if topic and topic.strip() and topic.strip().lower() != "untitled video":
        return _truncate_phrase(topic, 160), False
    if brief and brief.strip():
        first_line = next((line.strip() for line in brief.splitlines() if line.strip()), "")
        if first_line and first_line.lower() != "untitled video":
            return _truncate_phrase(first_line, 120), False
    return provisional_title("New project", created_at), False
