"""Regression tests for capture_session_summary.py request body construction.

Guards against the double-JSON-encoding bug where ``files_touched`` was stored
as a pre-serialized JSON string and then encoded a second time with the rest of
the request body — surfacing as escaped, slash-heavy blobs in the memories shown
inside Claude Code / Cursor / Codex / Antigravity (all four editors share this
script).
"""

from __future__ import annotations

def _capture_request_body(monkeypatch):
    """Patch the MCP call so store_summary posts nowhere; capture its arguments."""
    import capture_session_summary as css

    captured: dict = {}

    def fake_call(name, arguments, timeout=0):
        captured["name"] = name
        captured["body"] = arguments
        return {"event_id": "test"}

    monkeypatch.setattr(css, "call_tool", fake_call)
    return captured, css


def test_files_touched_is_json_array_not_double_encoded(monkeypatch):
    """files_touched must be a real JSON array, encoded exactly once."""
    captured, css = _capture_request_body(monkeypatch)
    files = ["mem0/memory/main.py", "src/client/index.ts"]

    css.store_summary(
        summary_prompt="did some work",
        user_id="u1",
        session_id="s1",
        project_id="p1",
        branch="main",
        files=files,
    )

    assert captured["name"] == "add_memory"
    files_touched = captured["body"]["metadata"]["files_touched"]
    assert isinstance(files_touched, list), (
        "files_touched must be a JSON array, not a double-encoded string; "
        f"got {type(files_touched).__name__}: {files_touched!r}"
    )
    assert files_touched == files


def test_files_touched_omitted_when_no_files(monkeypatch):
    """No files touched -> no files_touched key (unchanged behaviour)."""
    captured, css = _capture_request_body(monkeypatch)

    css.store_summary(
        summary_prompt="did some work",
        user_id="u1",
        session_id="s1",
        project_id="p1",
        branch="main",
        files=[],
    )

    assert "files_touched" not in captured["body"]["metadata"]


def test_reset_guard_skips_the_write(monkeypatch):
    import capture_session_summary as css

    monkeypatch.setattr(css, "is_capture_suppressed", lambda _session_id: True)
    monkeypatch.setattr(
        css,
        "call_tool",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("MCP write must be skipped")),
    )

    assert not css.store_summary(
        summary_prompt="cleanup result",
        user_id="u1",
        session_id="reset-session",
        project_id="p1",
        branch="main",
        files=[],
    )


def test_user_scoped_write_does_not_send_agent_instructions(monkeypatch, tmp_path):
    captured, css = _capture_request_body(monkeypatch)
    (tmp_path / "mem0.md").write_text(
        "## Instructions\nRemember durable decisions.\n\n"
        "## Agent Instructions\nRemember tool retries.\n",
        encoding="utf-8",
    )

    css.store_summary(
        summary_prompt="A durable decision was completed.",
        user_id="u1",
        session_id="s1",
        project_id="p1",
        branch="main",
        files=[],
        cwd=str(tmp_path),
    )

    assert "Project instructions: Remember durable decisions." in captured["body"]["custom_instructions"]
    assert "agent_custom_instructions" not in captured["body"]
