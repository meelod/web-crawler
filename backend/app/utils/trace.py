from __future__ import annotations

from datetime import datetime, timezone

from app.config import settings


def trace(message: str) -> None:
    """Emit explicit terminal traces for interview/debug sessions."""
    if not settings.trace_enabled:
        return
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    print(f"[TRACE {ts}Z] {message}", flush=True)

