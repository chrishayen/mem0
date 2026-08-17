"""Tests for Mem0 MCP identity injection and reset blocking."""

from __future__ import annotations


def test_add_injects_scope_without_fabricating_classification():
    from enforce_metadata_defaults import patch_tool_input

    patched = patch_tool_input(
        "add_memory",
        {"text": "A durable preference"},
        user_id="chris",
        app_id="project",
        session_id="session-1",
    )

    assert patched["user_id"] == "chris"
    assert patched["app_id"] == "project"
    assert patched["metadata"] == {"session_id": "session-1"}
    assert "infer" not in patched
    assert "files" not in patched["metadata"]
    assert "source" not in patched["metadata"]
    assert "type" not in patched["metadata"]
    assert "confidence" not in patched["metadata"]


def test_add_preserves_explicit_metadata_and_inference():
    from enforce_metadata_defaults import patch_tool_input

    original = {
        "text": "Remember this exactly",
        "infer": False,
        "metadata": {"type": "preference", "confidence": 1.0},
    }
    patched = patch_tool_input(
        "add_memory", original, user_id="chris", app_id="project", session_id="session-1"
    )

    assert patched["infer"] is False
    assert patched["metadata"] == {
        "type": "preference",
        "confidence": 1.0,
        "session_id": "session-1",
    }


def test_search_injects_both_identity_filters():
    from enforce_metadata_defaults import patch_tool_input

    patched = patch_tool_input(
        "search_memories",
        {"query": "architecture", "filters": {"metadata": {"type": "decision"}}},
        user_id="chris",
        app_id="project",
    )

    assert patched["filters"] == {
        "AND": [
            {"metadata": {"type": "decision"}},
            {"user_id": "chris"},
            {"app_id": "project"},
        ]
    }


def test_add_is_denied_during_reset_session():
    from enforce_metadata_defaults import build_hook_output

    result = build_hook_output(
        {"tool_name": "mcp__mem0__add_memory", "tool_input": {"text": "cleanup status"}},
        user_id="chris",
        app_id="project",
        session_id="session-1",
        capture_suppressed=True,
    )

    assert result["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "reset session" in result["hookSpecificOutput"]["permissionDecisionReason"]

