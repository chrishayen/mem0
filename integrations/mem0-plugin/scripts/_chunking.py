"""Shared content-chunking utilities for mem0-plugin import scripts."""

from __future__ import annotations

import hashlib
import re

MIN_CHUNK_CHARS = 50
MAX_CHUNK_CHARS = 10_000

MANAGED_BEGIN_RE = re.compile(r"^\s*<!--\s*BEGIN\s+(.+?)\s*-->\s*$", re.IGNORECASE)
MANAGED_END_RE = re.compile(r"^\s*<!--\s*END\s+(.+?)\s*-->\s*$", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"^_\s*add\b.+_\s*$", re.IGNORECASE)


def split_by_headers(content: str, header_prefix: str = "## ") -> list[str]:
    """Split content by Markdown header lines (e.g. '## ').

    The header line is included at the start of each chunk.
    Returns a list of non-empty chunk strings.
    """
    chunks: list[str] = []
    current_lines: list[str] = []

    for line in content.splitlines(keepends=True):
        if line.startswith(header_prefix) and current_lines:
            chunk = "".join(current_lines).strip()
            if chunk:
                chunks.append(chunk)
            current_lines = [line]
        else:
            current_lines.append(line)

    if current_lines:
        chunk = "".join(current_lines).strip()
        if chunk:
            chunks.append(chunk)

    return chunks


def split_by_hr_or_headers(content: str) -> list[str]:
    """Split content by '---' horizontal rules or '## ' headers.

    Used for .continue/rules.md which may use either convention.
    """
    import re

    # Split on lines that are exactly "---" or start with "## "
    chunks: list[str] = []
    current_lines: list[str] = []

    for line in content.splitlines(keepends=True):
        is_hr = re.match(r"^---\s*$", line)
        is_h2 = line.startswith("## ")

        if (is_hr or is_h2) and current_lines:
            chunk = "".join(current_lines).strip()
            if chunk:
                chunks.append(chunk)
            current_lines = [] if is_hr else [line]
        else:
            current_lines.append(line)

    if current_lines:
        chunk = "".join(current_lines).strip()
        if chunk:
            chunks.append(chunk)

    return chunks


def filter_and_truncate(chunks: list[str]) -> list[str]:
    """Filter out chunks shorter than MIN_CHUNK_CHARS, truncate long chunks."""
    result: list[str] = []
    for chunk in chunks:
        if len(chunk) < MIN_CHUNK_CHARS:
            continue
        if len(chunk) > MAX_CHUNK_CHARS:
            chunk = chunk[:MAX_CHUNK_CHARS]
        result.append(chunk)
    return result


def _managed_marker_key(value: str) -> str:
    value = re.sub(r"\s+v:\S+.*$", "", value, flags=re.IGNORECASE)
    value = re.sub(r":\s*generated\b.*$", "", value, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", value).strip().lower()


def split_markdown_import_units(content: str) -> list[str]:
    """Split Markdown while keeping generated BEGIN/END blocks atomic."""
    units: list[str] = []
    ordinary: list[str] = []
    managed: list[str] = []
    managed_key = ""

    def flush_ordinary() -> None:
        nonlocal ordinary
        if ordinary:
            units.extend(split_by_headers("".join(ordinary)))
            ordinary = []

    for line in content.splitlines(keepends=True):
        begin = MANAGED_BEGIN_RE.match(line)
        if not managed and begin:
            flush_ordinary()
            managed_key = _managed_marker_key(begin.group(1))
            managed = [line]
            continue
        if managed:
            managed.append(line)
            end = MANAGED_END_RE.match(line)
            if end and _managed_marker_key(end.group(1)) == managed_key:
                units.append("".join(managed).strip())
                managed = []
                managed_key = ""
            continue
        ordinary.append(line)

    if managed:
        ordinary.extend(managed)
    flush_ordinary()
    return [unit for unit in units if unit.strip()]


def is_placeholder_only(chunk: str) -> bool:
    """Return whether a Markdown unit contains only headings/template examples."""
    in_fence = False
    substantive: list[str] = []
    for raw_line in chunk.splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if not line or line.startswith("<!--") or line.startswith("-->"):
            continue
        if line.startswith("#"):
            continue
        if PLACEHOLDER_RE.match(line):
            continue
        if in_fence and line.startswith("#"):
            continue
        substantive.append(line)
    return not substantive


def chunk_fingerprint(chunk: str) -> str:
    """Return a formatting-insensitive fingerprint for exact content deduplication."""
    normalized = re.sub(r"<!--.*?-->", " ", chunk, flags=re.DOTALL)
    normalized = re.sub(r"[`#*_>\[\](){},.:;/'\"\\|-]+", " ", normalized.lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
