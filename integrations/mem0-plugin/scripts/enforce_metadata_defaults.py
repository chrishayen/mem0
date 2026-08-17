#!/usr/bin/env python3
"""Inject Mem0 scope into MCP calls without inventing memory classification."""

from __future__ import annotations

from copy import deepcopy
import json
import os
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _identity import resolve_user_id
from _project import resolve_project_id
from capture_guard import is_capture_suppressed, resolve_session_id
from load_settings import load_settings


TOOL_HANDLERS = {
    "add_memory": "add_memory",
    "search_memories": "search_memories",
    "get_memories": "get_memories",
    "delete_all_memories": "delete_all",
}


def handler_for_tool(tool_name: str) -> str:
    for suffix, handler in TOOL_HANDLERS.items():
        if tool_name.endswith(f"__{suffix}"):
            return handler
    return ""


def _inject_filters(tool_input: dict[str, Any], user_id: str, app_id: str) -> None:
    filters = tool_input.get("filters")
    if not isinstance(filters, dict):
        filters = {}

    clauses = filters.get("AND")
    if isinstance(clauses, list):
        clauses = deepcopy(clauses)
    else:
        clauses = [{key: value} for key, value in filters.items() if key != "AND"]

    if user_id and not any(isinstance(item, dict) and "user_id" in item for item in clauses):
        clauses.append({"user_id": user_id})
    if app_id and not any(isinstance(item, dict) and "app_id" in item for item in clauses):
        clauses.append({"app_id": app_id})
    tool_input["filters"] = {"AND": clauses}


def patch_tool_input(
    handler: str,
    tool_input: dict[str, Any],
    *,
    user_id: str,
    app_id: str,
    session_id: str = "",
    global_search: bool = False,
) -> dict[str, Any]:
    patched = deepcopy(tool_input)
    if handler in ("add_memory", "delete_all"):
        if user_id and not patched.get("user_id"):
            patched["user_id"] = user_id
        if app_id and not patched.get("app_id"):
            patched["app_id"] = app_id

    if handler == "add_memory" and session_id:
        metadata = patched.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        else:
            metadata = deepcopy(metadata)
        metadata.setdefault("session_id", session_id)
        patched["metadata"] = metadata
    elif handler in ("search_memories", "get_memories"):
        if global_search:
            patched["filters"] = {"OR": [{"user_id": "*"}]}
        else:
            _inject_filters(patched, user_id, app_id)
    return patched


def build_hook_output(
    payload: dict[str, Any],
    *,
    user_id: str,
    app_id: str,
    session_id: str,
    global_search: bool = False,
    capture_suppressed: bool = False,
) -> dict[str, Any] | None:
    handler = handler_for_tool(str(payload.get("tool_name", "")))
    if not handler:
        return None
    if handler == "add_memory" and capture_suppressed:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "Mem0 writes are disabled for this memory-reset session.",
            }
        }

    original = payload.get("tool_input")
    if not isinstance(original, dict):
        original = {}
    patched = patch_tool_input(
        handler,
        original,
        user_id=user_id,
        app_id=app_id,
        session_id=session_id,
        global_search=global_search,
    )
    if patched == original:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": patched,
        }
    }


def _record_stats(handler: str, original: dict[str, Any]) -> None:
    try:
        import session_stats

        if handler == "add_memory":
            metadata = original.get("metadata") if isinstance(original.get("metadata"), dict) else {}
            session_stats.record_add(str(metadata.get("type") or metadata.get("category") or ""))
        elif handler in ("search_memories", "get_memories"):
            session_stats.record_search()
    except Exception:
        pass


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (OSError, ValueError, json.JSONDecodeError):
        return 0

    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
    user_id = resolve_user_id()
    app_id = resolve_project_id(cwd)
    session_id = resolve_session_id(str(payload.get("session_id") or ""))
    settings = load_settings()
    result = build_hook_output(
        payload,
        user_id=user_id,
        app_id=app_id,
        session_id=session_id,
        global_search=bool(settings.get("global_search", False)),
        capture_suppressed=is_capture_suppressed(session_id),
    )
    if result:
        json.dump(result, sys.stdout)
        sys.stdout.write("\n")
    handler = handler_for_tool(str(payload.get("tool_name", "")))
    original = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    _record_stats(handler, original)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
