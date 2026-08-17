#!/usr/bin/env python3
"""Auto-import declarative project files into mem0.

Runs in the background from the SessionStart hook (startup only).
Imports CLAUDE.md, AGENTS.md, .cursorrules, .windsurfrules, mem0.md
into mem0 as project profile memories, skipping unchanged files via
SHA-256 hashing.

Input:  MEM0_CWD env var (optional, defaults to os.getcwd())
Output: stderr logs only (exit 0 always — must not block)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _chunking import (
    chunk_fingerprint,
    filter_and_truncate,
    is_placeholder_only,
    split_markdown_import_units,
)
from capture_guard import is_capture_suppressed
from _identity import resolve_user_id
from _project import resolve_branch, resolve_project_id, save_project_mapping
from _search import search_memories
from mcp_client import call_tool

log = logging.getLogger("mem0-auto-import")
log.setLevel(logging.DEBUG)
_handler = logging.StreamHandler(sys.stderr)
_handler.setFormatter(logging.Formatter("[mem0-auto-import] %(message)s"))
log.addHandler(_handler)

if os.environ.get("MEM0_DEBUG"):
    _log_dir = os.path.expanduser("~/.mem0")
    try:
        os.makedirs(_log_dir, exist_ok=True)
        _file_handler = logging.FileHandler(os.path.join(_log_dir, "hooks.log"))
        _file_handler.setFormatter(logging.Formatter("[mem0-auto-import] %(asctime)s %(message)s"))
        log.addHandler(_file_handler)
    except OSError:
        pass

MAX_FILE_SIZE = 100_000  # skip files over 100 KB
TARGET_FILES = ["CLAUDE.md", "AGENTS.md", ".cursorrules", ".windsurfrules", "mem0.md"]
HASH_STORE = os.path.expanduser("~/.mem0/file_hashes.json")
LOCK_FILE = os.path.expanduser("~/.mem0/auto_import.lock")


def _acquire_lock() -> bool:
    """Try to acquire a file lock. Returns False if another instance is running."""
    try:
        os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
        fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        try:
            mtime = os.path.getmtime(LOCK_FILE)
            import time
            if time.time() - mtime > 120:
                os.unlink(LOCK_FILE)
                return _acquire_lock()
        except OSError:
            pass
        return False


def _release_lock() -> None:
    try:
        os.unlink(LOCK_FILE)
    except OSError:
        pass


def _git_root(cwd: str) -> str:
    """Return the git repo root, or empty string if not in a repo."""
    import subprocess
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd, capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def sha256_file(path: str) -> str:
    """Return the hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_hashes() -> dict[str, str]:
    """Load the hash store from disk; return empty dict on any error."""
    if not os.path.isfile(HASH_STORE):
        return {}
    try:
        with open(HASH_STORE) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def save_hashes(hashes: dict[str, str]) -> None:
    """Persist the hash store to disk."""
    mem0_dir = os.path.expanduser("~/.mem0")
    os.makedirs(mem0_dir, exist_ok=True)
    try:
        with open(HASH_STORE, "w") as f:
            json.dump(hashes, f, indent=2)
    except OSError as e:
        log.warning("Could not save hash store: %s", e)


def already_imported(user_id: str, project_id: str, filename: str) -> bool:
    results = search_memories(
        user_id,
        project_id,
        filename,
        metadata_filters={"source": "auto-import"},
        top_k=10,
        threshold=0.0,
    )
    for result in results:
        meta = result.get("metadata", {}) if isinstance(result, dict) else {}
        file_field = meta.get("file", "")
        if file_field == filename or file_field.startswith(f"{filename}["):
            return True
    return False


def _delete_stale_chunks(user_id: str, project_id: str, filename: str) -> int:
    """Find and delete existing chunks for a file before re-import. Returns count deleted."""
    results = search_memories(
        user_id,
        project_id,
        filename,
        metadata_filters={"source": "auto-import"},
        top_k=20,
        threshold=0.0,
    )
    ids_to_delete = []
    for result in results:
        if not isinstance(result, dict):
            continue
        meta = result.get("metadata", {})
        file_field = meta.get("file", "")
        if file_field == filename or file_field.startswith(f"{filename}["):
            mid = result.get("id")
            if mid:
                ids_to_delete.append(mid)

    deleted = 0
    for mid in ids_to_delete:
        try:
            call_tool("delete_memory", {"memory_id": mid}, timeout=10)
            deleted += 1
        except Exception as e:
            log.warning("Failed to delete stale chunk %s: %s", mid, e)

    if deleted:
        log.info("Deleted %d stale chunk(s) for %s before re-import", deleted, filename)
    return deleted


def determine_import_action(
    cached_hash: str | None,
    current_hash: str,
    *,
    server_has_chunks: bool,
) -> str:
    """Return ``skip``, ``replace``, or ``import`` for one project file."""
    if cached_hash == current_hash and server_has_chunks:
        return "skip"
    if server_has_chunks:
        return "replace"
    return "import"


def prepare_import_chunks(
    content: str,
    *,
    is_markdown: bool,
    seen_fingerprints: set[str],
) -> list[str]:
    """Build meaningful, normalized-deduplicated units for one import run."""
    raw_chunks = split_markdown_import_units(content) if is_markdown else [content]
    chunks = filter_and_truncate(raw_chunks)
    prepared: list[str] = []
    for chunk in chunks:
        if is_markdown and is_placeholder_only(chunk):
            continue
        fingerprint = chunk_fingerprint(chunk)
        if fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)
        prepared.append(chunk)
    return prepared


def post_memory(content: str, user_id: str, filename: str, project_id: str, branch: str = "") -> bool:
    """Store a project profile through the configured Mem0 MCP server."""
    if is_capture_suppressed():
        log.info("Capture suppressed for reset session; skipping %s", filename)
        return False
    metadata = {
        "type": "project_profile",
        "file": filename,
        "source": "auto-import",
    }
    if branch:
        metadata["branch"] = branch
    body = {
        "messages": [
            {
                "role": "user",
                "content": f"## Project Profile: {filename}\n\nProject: {project_id}\n\n{content}",
            }
        ],
        "user_id": user_id,
        "app_id": project_id,
        "metadata": metadata,
        "infer": False,
    }

    try:
        call_tool("add_memory", body)
        log.info("Imported %s (project=%s)", filename, project_id)
        return True
    except Exception as e:
        log.warning("MCP call failed for %s: %s", filename, e)
        return False


def main() -> None:
    cwd = os.environ.get("MEM0_CWD", "").strip() or os.getcwd()
    user_id = resolve_user_id()
    project_id = resolve_project_id(cwd)
    branch = resolve_branch(cwd)

    save_project_mapping(cwd, project_id)

    git_root = _git_root(cwd)
    search_dirs = [cwd]
    if git_root and os.path.realpath(git_root) != os.path.realpath(cwd):
        search_dirs.append(git_root)

    log.debug("Auto-import started: cwd=%s git_root=%s project=%s user=%s branch=%s", cwd, git_root or "(none)", project_id, user_id, branch)

    hashes = load_hashes()
    updated = False
    seen_content_hashes: set[str] = set()
    seen_chunk_fingerprints: set[str] = set()

    for filename in TARGET_FILES:
        filepath = ""
        for search_dir in search_dirs:
            candidate = os.path.join(search_dir, filename)
            if os.path.isfile(candidate):
                filepath = candidate
                break

        if not filepath:
            log.debug("Not found, skipping: %s", filename)
            continue

        filepath = os.path.realpath(filepath)

        try:
            file_size = os.path.getsize(filepath)
        except OSError:
            log.debug("Cannot stat %s, skipping", filename)
            continue

        if file_size > MAX_FILE_SIZE:
            log.debug("Skipping %s: size %d exceeds %d bytes", filename, file_size, MAX_FILE_SIZE)
            continue

        try:
            current_hash = sha256_file(filepath)
        except OSError as e:
            log.debug("Cannot hash %s: %s", filename, e)
            continue

        if current_hash in seen_content_hashes:
            log.debug("Duplicate content, skipping: %s (same as earlier file)", filename)
            continue
        seen_content_hashes.add(current_hash)

        hash_key = f"{project_id}:{branch}:{filename}" if branch else f"{project_id}:{filename}"
        server_has_chunks = already_imported(user_id, project_id, filename)
        action = determine_import_action(
            hashes.get(hash_key),
            current_hash,
            server_has_chunks=server_has_chunks,
        )
        if action == "skip":
            log.debug("Unchanged and still in mem0, skipping: %s", filename)
            continue
        if action == "import" and hashes.get(hash_key) == current_hash:
            log.info("Hash matches but memories missing server-side, re-importing: %s", filename)

        try:
            with open(filepath, encoding="utf-8", errors="replace") as f:
                content = f.read()
        except OSError as e:
            log.debug("Cannot read %s: %s", filename, e)
            continue

        if action == "replace":
            _delete_stale_chunks(user_id, project_id, filename)

        is_markdown = filename.endswith(".md")
        chunks = prepare_import_chunks(
            content,
            is_markdown=is_markdown,
            seen_fingerprints=seen_chunk_fingerprints,
        )

        if not chunks:
            log.debug("No meaningful unique content to import: %s", filename)
            hashes[hash_key] = current_hash
            updated = True
            continue

        success = True
        for i, chunk in enumerate(chunks):
            chunk_name = f"{filename}[{i+1}/{len(chunks)}]" if len(chunks) > 1 else filename
            if not post_memory(chunk, user_id, chunk_name, project_id, branch):
                success = False

        if success:
            hashes[hash_key] = current_hash
            updated = True

    if updated:
        save_hashes(hashes)
    else:
        log.debug("No files imported this run")


if __name__ == "__main__":
    if not _acquire_lock():
        log.debug("Another auto_import instance is running — skipping")
        sys.exit(0)
    try:
        main()
    except Exception as e:
        log.error("Unexpected error: %s", e)
    finally:
        _release_lock()
    sys.exit(0)
