"""Regression tests for the lifecycle hooks' MCP transport."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent
SELF_HOSTED_URL = "https://frank.flamingo-yo.ts.net:8890/mcp"


def _response(payload: dict | str):
    response = MagicMock()
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    response.read.return_value = raw.encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def _tool_result(payload: object) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "isError": False,
        },
    }


def test_environment_url_drives_json_rpc_without_mem0_api_key(monkeypatch):
    """Self-hosted hooks must use MEM0_MCP_URL and never leak MEM0_API_KEY."""
    import mcp_client

    captured: dict = {}

    def fake_urlopen(request, timeout=0):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _response(_tool_result({"results": [{"id": "memory-1"}]}))

    monkeypatch.setenv("MEM0_MCP_URL", "https://memory.example.test/mcp")
    monkeypatch.setenv("MEM0_API_KEY", "must-not-be-sent")
    monkeypatch.setattr(mcp_client.urllib.request, "urlopen", fake_urlopen)

    result = mcp_client.call_tool(
        "search_memories",
        {"query": "transport decision", "user_id": "u1", "app_id": "p1"},
        timeout=7,
    )

    assert result == {"results": [{"id": "memory-1"}]}
    assert captured["url"] == "https://memory.example.test/mcp"
    assert captured["timeout"] == 7
    assert captured["body"] == {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "search_memories",
            "arguments": {"query": "transport decision", "user_id": "u1", "app_id": "p1"},
        },
    }
    assert "Authorization" not in captured["headers"]


def test_manifest_url_is_the_default(monkeypatch, tmp_path):
    """Hooks and the registered Codex MCP server share one default URL."""
    import mcp_client

    manifest = tmp_path / ".codex-mcp.json"
    manifest.write_text(
        json.dumps({"mcpServers": {"mem0": {"url": "https://frank.example.test/mcp"}}}),
        encoding="utf-8",
    )
    monkeypatch.delenv("MEM0_MCP_URL", raising=False)

    client = mcp_client.McpClient.from_environment(manifest_path=manifest)

    assert client.url == "https://frank.example.test/mcp"


def test_missing_url_fails_closed(monkeypatch, tmp_path):
    """A missing endpoint must not silently fall back to Mem0 Cloud."""
    import mcp_client

    monkeypatch.delenv("MEM0_MCP_URL", raising=False)

    with pytest.raises(mcp_client.McpConfigurationError, match="MEM0_MCP_URL"):
        mcp_client.McpClient.from_environment(manifest_path=tmp_path / "missing.json")


def test_streamable_http_sse_response_is_supported(monkeypatch):
    """MCP Streamable HTTP servers may return JSON-RPC inside an SSE data event."""
    import mcp_client

    event = f"event: message\ndata: {json.dumps(_tool_result({'results': []}))}\n\n"
    monkeypatch.setenv("MEM0_MCP_URL", "https://memory.example.test/mcp")
    monkeypatch.setattr(mcp_client.urllib.request, "urlopen", lambda *_args, **_kwargs: _response(event))

    assert mcp_client.call_tool("search_memories", {"query": "x"}) == {"results": []}


def test_tool_error_raises_a_transport_error(monkeypatch):
    import mcp_client

    monkeypatch.setenv("MEM0_MCP_URL", "https://memory.example.test/mcp")
    monkeypatch.setattr(
        mcp_client.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: _response(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "content": [{"type": "text", "text": "backend unavailable"}],
                    "isError": True,
                },
            }
        ),
    )

    with pytest.raises(mcp_client.McpToolError, match="backend unavailable"):
        mcp_client.call_tool("search_memories", {"query": "x"})


def test_all_editor_manifests_use_the_self_hosted_endpoint_without_auth():
    configs = [
        (".codex-mcp.json", "url"),
        (".mcp.json", "url"),
        (".cursor-mcp.json", "url"),
        ("mcp_config.json", "serverUrl"),
    ]
    for relative_path, url_key in configs:
        server = json.loads((PLUGIN_DIR / relative_path).read_text(encoding="utf-8"))["mcpServers"]["mem0"]
        assert server[url_key] == SELF_HOSTED_URL
        assert "headers" not in server
        assert "bearer_token_env_var" not in server

    kimi = json.loads((PLUGIN_DIR / ".kimi-plugin/plugin.json").read_text(encoding="utf-8"))
    server = kimi["mcpServers"]["mem0"]
    assert server["url"] == SELF_HOSTED_URL
    assert "headers" not in server
    assert "bearerTokenEnvVar" not in server


def test_lifecycle_hooks_have_no_cloud_transport_or_api_key_guard():
    hook_files = [
        "on_session_start.sh",
        "on_user_prompt.sh",
        "on_file_read.sh",
        "on_file_read_cursor.sh",
        "bash_error_context.py",
        "capture_guard.py",
        "enforce_metadata_defaults.py",
        "on_stop.sh",
        "on_stop_cursor.sh",
        "on_pre_compact.sh",
        "auto_capture.py",
        "auto_import.py",
        "capture_compact_summary.py",
        "capture_session_summary.py",
        "file_context.py",
        "on_pre_compact.py",
        "session_timeline.py",
    ]
    for name in hook_files:
        source = (PLUGIN_DIR / "scripts" / name).read_text(encoding="utf-8")
        assert "api.mem0.ai" not in source, name
        assert "mcp.mem0.ai" not in source, name
        assert "MEM0_API_KEY" not in source, name
