#!/usr/bin/env python3
"""Suppress Mem0 writes for one session while a destructive reset runs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys


MARKER_PATH = Path.home() / ".mem0" / "capture-suppression.json"


def resolve_session_id(session_id: str = "") -> str:
    """Resolve the active session without inventing a cross-session default."""
    if session_id:
        return session_id
    if os.environ.get("MEM0_SESSION_ID"):
        return os.environ["MEM0_SESSION_ID"]
    session_file = Path("/tmp") / f"mem0_session_id_{os.environ.get('USER', 'default')}"
    try:
        return session_file.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _read_marker() -> dict[str, str]:
    try:
        value = json.loads(MARKER_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def suppress_session(session_id: str = "") -> str:
    """Mark one concrete session as unable to write memories."""
    resolved = resolve_session_id(session_id)
    if not resolved:
        raise ValueError("A Mem0 session id is required to suppress capture")
    MARKER_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = MARKER_PATH.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"session_id": resolved, "reason": "memory-reset"}),
        encoding="utf-8",
    )
    temporary.replace(MARKER_PATH)
    return resolved


def is_capture_suppressed(session_id: str = "") -> bool:
    """Return whether writes are disabled for the resolved active session."""
    resolved = resolve_session_id(session_id)
    marker_session = _read_marker().get("session_id", "")
    return bool(resolved and marker_session == resolved)


def begin_session(session_id: str) -> bool:
    """Keep same-session suppression, or clear it for a genuinely new session."""
    marker_session = _read_marker().get("session_id", "")
    if not marker_session:
        return False
    if marker_session == session_id:
        return True
    try:
        MARKER_PATH.unlink()
    except FileNotFoundError:
        pass
    return False


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    session_id = sys.argv[2] if len(sys.argv) > 2 else ""
    try:
        if command == "suppress":
            print(suppress_session(session_id))
        elif command == "begin":
            return 0 if begin_session(resolve_session_id(session_id)) else 1
        elif command == "check":
            return 0 if is_capture_suppressed(session_id) else 1
        else:
            return 2
    except (OSError, ValueError):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

