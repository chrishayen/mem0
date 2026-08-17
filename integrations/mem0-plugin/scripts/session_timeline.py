#!/usr/bin/env python3
"""Fetch recent memories and counts for SessionStart.

Queries the configured Mem0 MCP server for the most recent memories in the project
and formats them as a compact activity timeline injected below the
existing SessionStart banner.

Input:  env vars for identity (MEM0_MCP_URL, MEM0_RESOLVED_USER_ID, etc.)
Output: Compact timeline text to stdout (empty if nothing found)
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _formatting import TYPE_ICONS, format_age
from _identity import resolve_user_id
from _project import resolve_project_id
from mcp_client import call_tool

MAX_RECENT = 10
MAX_SUMMARIES = 3
FETCH_TIMEOUT = 5


def _fetch_page(user_id: str, project_id: str, page_size: int) -> dict:
    global_search = os.environ.get("MEM0_GLOBAL_SEARCH", "false") == "true"

    if global_search:
        filters = {"OR": [{"user_id": "*"}]}
    else:
        filters = {"AND": [{"user_id": user_id}, {"app_id": project_id}]}

    try:
        result = call_tool(
            "get_memories",
            {
                "filters": filters,
                "user_id": user_id,
                "app_id": project_id,
                "page": 1,
                "page_size": page_size,
            },
            timeout=FETCH_TIMEOUT,
        )
        return result if isinstance(result, dict) else {"results": result if isinstance(result, list) else []}
    except Exception:
        return {"results": []}


def fetch_recent_memories(user_id: str, project_id: str) -> list[dict]:
    """Fetch the most recent memories for this project."""
    return _fetch_page(user_id, project_id, MAX_RECENT).get("results", [])[:MAX_RECENT]


def fetch_memory_count(user_id: str, project_id: str) -> int | None:
    """Return the project memory count, or None when the MCP call fails."""
    result = _fetch_page(user_id, project_id, 1)
    count = result.get("count")
    return count if isinstance(count, int) else None


def format_timeline(memories: list[dict]) -> str:
    """Format memories into a compact recent activity timeline."""
    if not memories:
        return ""

    lines = ["### Recent Activity", ""]

    for m in memories:
        mid = m.get("id", "?")[:8]
        text = (m.get("memory", "") or "")[:120].replace("\n", " ").strip()
        meta = m.get("metadata") or {}
        cat = meta.get("type", "unknown")
        icon = TYPE_ICONS.get(cat, "❓")
        age = format_age(m)
        age_str = f" ({age})" if age else ""
        lines.append(f"- {icon} [{cat}]{age_str} {text} [mem0:{mid}]")

    lines.append("")
    lines.append("Search mem0 for details on any of these, or for past decisions and task learnings relevant to the current task.")

    return "\n".join(lines)


def main():
    user_id = resolve_user_id()
    project_id = resolve_project_id(os.environ.get("MEM0_CWD"))

    if "--count" in sys.argv[1:]:
        count = fetch_memory_count(user_id, project_id)
        print(count if count is not None else "?")
        return

    memories = fetch_recent_memories(user_id, project_id)
    if not memories:
        return

    timeline = format_timeline(memories)
    if timeline:
        print(timeline, end="")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
