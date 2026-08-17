#!/usr/bin/env python3
"""Inject prior Mem0 fixes only after a Bash command genuinely fails."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import sys
from typing import Any, Callable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _identity import resolve_user_id
from _project import resolve_project_id
from _search import format_results_for_context, search_memories


EXTENSIONS = r"py|ts|tsx|js|jsx|mjs|cjs|rs|go|rb|java|sh"
SOURCE_DISPLAY_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:cat|sed|rg|grep|head|tail|less|more|bat|awk)\b"
)
PYTHON_EXCEPTION_RE = re.compile(
    r"^\s*(?:[A-Za-z_][\w.]*(?:Error|Exception|Interrupt)|SystemExit):\s*.+$",
    re.MULTILINE,
)
RUST_ERROR_RE = re.compile(r"^error\[E\d+\]:\s*.+$", re.MULTILINE)
PANIC_RE = re.compile(r"^\s*(?:thread '.+' panicked at|panic:|FATAL:|fatal:)\s*.+$", re.MULTILINE)
TEST_FAILURE_RE = re.compile(r"^\s*(?:FAILED\s+\S+::\S+|=+\s+FAILURES\s+=+)\s*$", re.MULTILINE)

PYTHON_FRAME_RE = re.compile(
    rf'^\s*File\s+["\']([^"\']+\.(?:{EXTENSIONS}))["\'],\s+line\s+\d+',
    re.MULTILINE,
)
JS_FRAME_RE = re.compile(
    rf"^\s*at\s+(?:.+?\s+\()?((?:[A-Za-z]:)?[^()\s]+\.(?:{EXTENSIONS})):\d+(?::\d+)?\)?\s*$",
    re.MULTILINE,
)
COMPILER_FRAME_RE = re.compile(
    rf"^\s*-->\s+(.+?\.(?:{EXTENSIONS})):\d+:\d+\s*$",
    re.MULTILINE,
)
COMPILER_ERROR_RE = re.compile(
    rf"^(.+?\.(?:{EXTENSIONS})):\d+(?::\d+)?:\s+(?:fatal\s+)?error:",
    re.MULTILINE,
)


@dataclass(frozen=True)
class Failure:
    command: str
    output: str
    error_line: str
    files: tuple[str, ...]
    exit_code: int | None = None


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            else:
                parts.append(_text(item))
        return "\n".join(part for part in parts if part)
    if isinstance(value, dict):
        for key in ("output", "stdout", "stderr", "text", "message", "content"):
            if key in value:
                rendered = _text(value[key])
                if rendered:
                    return rendered
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _response_details(response: Any) -> tuple[str, bool | None, int | None]:
    if isinstance(response, str):
        stripped = response.strip()
        if stripped.startswith(("{", "[")):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                pass
            else:
                return _response_details(parsed)
        return response, None, None

    if isinstance(response, dict):
        exit_code = None
        for key in ("exit_code", "exitCode", "return_code", "returncode"):
            value = response.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                exit_code = value
                break
        if exit_code is not None:
            return _text(response), exit_code != 0, exit_code
        for key in ("isError", "is_error"):
            if isinstance(response.get(key), bool):
                return _text(response), response[key], None
        for key in ("success", "ok"):
            if isinstance(response.get(key), bool):
                return _text(response), not response[key], None
        return _text(response), None, None

    return _text(response), None, None


def _has_structural_failure(output: str) -> bool:
    if "Traceback (most recent call last):" in output and PYTHON_EXCEPTION_RE.search(output):
        return True
    if RUST_ERROR_RE.search(output) and (
        COMPILER_FRAME_RE.search(output) or "could not compile" in output
    ):
        return True
    if PANIC_RE.search(output) or TEST_FAILURE_RE.search(output):
        return True
    node_error = re.search(r"^\s*[A-Za-z_$][\w.$]*(?:Error|Exception):\s*.+$", output, re.MULTILINE)
    return bool(node_error and JS_FRAME_RE.search(output))


def extract_trace_files(output: str) -> tuple[str, ...]:
    """Extract paths only from complete stack and compiler frame syntax."""
    candidates: list[str] = []
    for pattern in (PYTHON_FRAME_RE, JS_FRAME_RE, COMPILER_FRAME_RE, COMPILER_ERROR_RE):
        candidates.extend(match.group(1) for match in pattern.finditer(output))
    unique = []
    for candidate in candidates:
        cleaned = candidate.removeprefix("file://")
        if cleaned not in unique:
            unique.append(cleaned)
    return tuple(unique[:5])


def _select_error_line(output: str, exit_code: int | None) -> str:
    python_lines = PYTHON_EXCEPTION_RE.findall(output)
    if python_lines:
        return python_lines[-1].strip()[:160]
    for pattern in (RUST_ERROR_RE, PANIC_RE):
        match = pattern.search(output)
        if match:
            return match.group(0).strip()[:160]
    for line in output.splitlines():
        if line.lstrip().startswith("FAILED "):
            return line.strip()[:160]
    meaningful = [line.strip() for line in output.splitlines() if line.strip()]
    if meaningful:
        return meaningful[-1][:160]
    if exit_code is not None:
        return f"Command exited with status {exit_code}"
    return "Command failed"


def analyze_hook_input(payload: dict[str, Any]) -> Failure | None:
    tool_input = payload.get("tool_input")
    command = tool_input.get("command", "") if isinstance(tool_input, dict) else ""
    output, explicit_failure, exit_code = _response_details(payload.get("tool_response"))

    if explicit_failure is False:
        return None
    if explicit_failure is None:
        if SOURCE_DISPLAY_RE.search(command) or not _has_structural_failure(output):
            return None

    return Failure(
        command=command,
        output=output,
        error_line=_select_error_line(output, exit_code),
        files=extract_trace_files(output),
        exit_code=exit_code,
    )


def run_hook(
    payload: dict[str, Any],
    *,
    search_fn: Callable[..., list[dict]] = search_memories,
    user_id: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any] | None:
    failure = analyze_hook_input(payload)
    if failure is None:
        return None

    resolved_user = user_id or resolve_user_id()
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
    resolved_project = project_id or resolve_project_id(cwd)
    query = failure.error_line[:80]
    memories: list[dict] = []
    seen: set[str] = set()
    for memory_type in ("anti_pattern", "bug_fix"):
        try:
            results = search_fn(
                resolved_user,
                resolved_project,
                query,
                metadata_type=memory_type,
                top_k=3,
            )
        except Exception:
            results = []
        for memory in results:
            memory_id = memory.get("id", "") if isinstance(memory, dict) else ""
            if memory_id and memory_id not in seen:
                seen.add(memory_id)
                memories.append(memory)

    command = failure.command[:300] or "shell command"
    context = [
        "Error detected in command output",
        "",
        f"`{command}` failed:",
        f"> {failure.error_line}",
    ]
    if failure.files:
        context.extend(["", "Files in stack trace:", *(f"  - {path}" for path in failure.files)])
    if memories:
        prior = format_results_for_context(memories, heading="Prior error memories").strip()
        if prior:
            context.extend(["", prior])
    context.extend(
        [
            "",
            "No memory was stored by this hook. After resolving the failure, save one concise reusable root-cause/fix only if it will matter again.",
        ]
    )
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": "\n".join(context),
        }
    }


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        result = run_hook(payload)
    except (OSError, ValueError, json.JSONDecodeError):
        return 0
    if result:
        json.dump(result, sys.stdout)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

