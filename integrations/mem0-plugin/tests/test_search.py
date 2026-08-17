"""Tests for the shared Mem0 MCP search helper."""

from __future__ import annotations

from unittest.mock import patch


def test_search_memories_returns_results():
    from _search import search_memories

    fake_results = [
        {"id": "abc123", "memory": "Use Postgres for auth", "metadata": {"type": "decision"}},
        {"id": "def456", "memory": "Never use floats for money", "metadata": {"type": "anti_pattern"}},
    ]

    with patch("_search.call_tool", return_value={"results": fake_results}):
        results = search_memories("user1", "proj1", "auth decisions")

    assert len(results) == 2
    assert results[0]["id"] == "abc123"


def test_search_memories_scopes_identity_and_metadata():
    from _search import search_memories

    captured = {}

    def fake_call(name, arguments, timeout=0):
        captured.update({"name": name, "arguments": arguments, "timeout": timeout})
        return {"results": []}

    with patch("_search.call_tool", side_effect=fake_call):
        search_memories("user", "proj", "query", metadata_type="decision")

    assert captured["name"] == "search_memories"
    assert captured["arguments"]["user_id"] == "user"
    assert captured["arguments"]["app_id"] == "proj"
    filters = captured["arguments"]["filters"]
    assert {"user_id": "user"} in filters["AND"]
    assert {"app_id": "proj"} in filters["AND"]
    assert {"metadata": {"type": "decision"}} in filters["AND"]


def test_search_memories_handles_mcp_error(capsys):
    from _search import search_memories

    with patch("_search.call_tool", side_effect=RuntimeError("429 Too Many Requests")):
        results = search_memories("user", "proj", "query")

    assert results == []
    err = capsys.readouterr().err
    assert "429" in err
    assert "Too Many Requests" in err


def test_search_memories_handles_list_response():
    from _search import search_memories

    with patch("_search.call_tool", return_value=[{"id": "abc", "memory": "test"}]):
        results = search_memories("user", "proj", "query")

    assert len(results) == 1


def test_search_memories_respects_top_k():
    from _search import search_memories

    captured = {}

    def fake_call(_name, arguments, timeout=0):
        captured.update(arguments)
        return {"results": []}

    with patch("_search.call_tool", side_effect=fake_call):
        search_memories("user", "proj", "query", top_k=5)

    assert captured["top_k"] == 5


def test_search_memories_happy_path_is_silent(capsys):
    from _search import search_memories

    with patch("_search.call_tool", return_value={"results": []}):
        results = search_memories("user", "proj", "query")

    assert results == []
    assert capsys.readouterr().err == ""


def test_search_memories_omits_rerank_by_default():
    from _search import search_memories

    captured = {}

    def fake_call(_name, arguments, timeout=0):
        captured.update(arguments)
        return {"results": []}

    with patch("_search.call_tool", side_effect=fake_call):
        search_memories("user", "proj", "query")

    assert "rerank" not in captured


def test_search_memories_forwards_rerank_true():
    from _search import search_memories

    captured = {}

    def fake_call(_name, arguments, timeout=0):
        captured.update(arguments)
        return {"results": []}

    with patch("_search.call_tool", side_effect=fake_call):
        search_memories("user", "proj", "query", rerank=True)

    assert captured["rerank"] is True


def test_should_rerank_defaults_true(monkeypatch):
    from _search import should_rerank

    monkeypatch.delenv("MEM0_RERANK", raising=False)
    assert should_rerank() is True


def test_should_rerank_opt_out_values(monkeypatch):
    from _search import should_rerank

    for falsey in ("0", "false", "False", "NO", "off", ""):
        monkeypatch.setenv("MEM0_RERANK", falsey)
        assert should_rerank() is False, falsey

    for truthy in ("1", "true", "yes", "on"):
        monkeypatch.setenv("MEM0_RERANK", truthy)
        assert should_rerank() is True, truthy


def test_format_results_for_context():
    from _search import format_results_for_context

    memories = [
        {"id": "abc12345-long-id", "memory": "Use Postgres for auth", "metadata": {"type": "decision"}},
        {"id": "def67890-long-id", "memory": "JWT tokens expire in 1h", "metadata": {"type": "convention"}},
    ]

    output = format_results_for_context(memories, heading="Relevant memories")
    assert "Relevant memories" in output
    assert "[decision]" in output
    assert "Use Postgres for auth" in output
    assert "abc12345" in output
