"""Resolve the default and project-specific Mem0 extraction policy.

A repo's ``mem0.md`` can carry two prose sections that steer what Mem0 extracts:

    ## Instructions
    Remember architecture decisions and conventions. Ignore debug noise and secrets.

    ## Agent Instructions
    For agent-scoped memories, focus on the tools and task outcomes.

``## Instructions`` maps to Mem0's ``custom_instructions`` (user/project-scoped
extraction) and ``## Agent Instructions`` to ``agent_custom_instructions``
(agent-scoped extraction). Both are passed verbatim on memory writes, so the
policy lives in the repo, travels with it, and is shared by the whole team.

The hook writers call :func:`load_instructions` and merge the result into their
``/v3/memories/add`` body. Returns only the keys that are actually set, so a
project with no policy still receives the plugin's conservative baseline.
"""

from __future__ import annotations

import os

from parse_mem0_config import load_full_config


DEFAULT_EXTRACTION_INSTRUCTIONS = (
    "Store only reusable facts: durable user preferences or constraints, confirmed "
    "decisions and conventions, completed outcomes with lasting consequences, and "
    "resolved root causes with reusable fixes. Exclude routine progress, test or health "
    "status, installation steps, raw command output, transient errors, unconfirmed plans, "
    "memory-management housekeeping, and secrets. Preserve who said each fact; do not "
    "attribute assistant-authored recommendations or actions to the user. If nothing is "
    "durable and reusable, extract no memory."
)


def load_instructions(cwd: str | None = None) -> dict[str, str]:
    """Return the extraction policy for the project at *cwd* (defaults to the
    ``MEM0_CWD`` env var, then the process cwd).

    Keys (present only when non-empty):
      - ``custom_instructions``       from ``## Instructions``
      - ``agent_custom_instructions`` from ``## Agent Instructions``
    """
    if cwd is None:
        cwd = os.environ.get("MEM0_CWD") or os.getcwd()

    try:
        config = load_full_config(cwd)
    except Exception:
        config = {}

    out: dict[str, str] = {"custom_instructions": DEFAULT_EXTRACTION_INSTRUCTIONS}
    custom = config.get("instructions")
    if isinstance(custom, str) and custom.strip():
        out["custom_instructions"] = (
            f"{DEFAULT_EXTRACTION_INSTRUCTIONS} Project instructions: {custom.strip()}"
        )
    agent = config.get("agent_instructions")
    if isinstance(agent, str) and agent.strip():
        out["agent_custom_instructions"] = agent.strip()
    return out
