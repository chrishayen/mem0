"""Focused tests for project-file auto-import decisions and chunk cleanup."""

from __future__ import annotations


def test_changed_file_with_server_chunks_is_replaced():
    from auto_import import determine_import_action

    assert determine_import_action("old", "new", server_has_chunks=True) == "replace"


def test_unchanged_file_with_server_chunks_is_skipped():
    from auto_import import determine_import_action

    assert determine_import_action("same", "same", server_has_chunks=True) == "skip"


def test_server_wipe_forces_reimport_even_when_hash_matches():
    from auto_import import determine_import_action

    assert determine_import_action("same", "same", server_has_chunks=False) == "import"


def test_placeholder_only_sections_are_filtered():
    from auto_import import prepare_import_chunks

    content = """\
## Build & Test

_Add your build and test commands here_

```bash
# Example:
# npm install
# npm test
```

## Architecture Overview

_Add a brief overview of your project architecture_
"""

    assert prepare_import_chunks(content, is_markdown=True, seen_fingerprints=set()) == []


def test_identical_managed_block_is_imported_once_across_files():
    from auto_import import prepare_import_chunks

    block = """\
<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:abc -->
## Beads Issue Tracker
Use bd for durable issue tracking and run bd prime for workflow context.
<!-- END BEADS INTEGRATION -->
"""
    seen = set()

    first = prepare_import_chunks(block, is_markdown=True, seen_fingerprints=seen)
    second = prepare_import_chunks(block, is_markdown=True, seen_fingerprints=seen)

    assert len(first) == 1
    assert second == []


def test_reset_guard_prevents_project_profile_write(monkeypatch):
    import auto_import

    monkeypatch.setattr(auto_import, "is_capture_suppressed", lambda: True)
    monkeypatch.setattr(
        auto_import,
        "call_tool",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("MCP write must be skipped")),
    )

    assert not auto_import.post_memory("profile", "chris", "AGENTS.md", "project")
