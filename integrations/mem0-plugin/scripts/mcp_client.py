"""Minimal Streamable HTTP client for lifecycle-hook Mem0 operations."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_TIMEOUT = 15
DEFAULT_MANIFEST_PATH = Path(__file__).resolve().parent.parent / ".codex-mcp.json"


class McpError(RuntimeError):
    """Base error for lifecycle-hook MCP operations."""


class McpConfigurationError(McpError):
    """Raised when no valid self-hosted MCP endpoint is configured."""


class McpProtocolError(McpError):
    """Raised when the server returns an invalid JSON-RPC response."""


class McpToolError(McpError):
    """Raised when an MCP tool reports an application error."""


def _manifest_url(path: Path) -> str:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        return str(document["mcpServers"]["mem0"]["url"]).strip()
    except (OSError, KeyError, TypeError, ValueError):
        return ""


def _validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise McpConfigurationError(f"Invalid Mem0 MCP URL: {url!r}")
    return url


def _decode_json_rpc(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        raise McpProtocolError("Mem0 MCP returned an empty response")

    if text.startswith(("event:", "data:")):
        data_lines = [line[5:].lstrip() for line in text.splitlines() if line.startswith("data:")]
        text = "\n".join(data_lines)

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise McpProtocolError("Mem0 MCP returned invalid JSON") from exc

    if not isinstance(payload, dict):
        raise McpProtocolError("Mem0 MCP returned a non-object JSON-RPC response")
    return payload


def _content_text(result: dict[str, Any]) -> str:
    parts = []
    for item in result.get("content", []):
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
    return "\n".join(part for part in parts if part)


def _unwrap_tool_result(payload: dict[str, Any]) -> Any:
    if "error" in payload:
        error = payload["error"]
        message = error.get("message", str(error)) if isinstance(error, dict) else str(error)
        raise McpToolError(message)

    result = payload.get("result")
    if not isinstance(result, dict):
        raise McpProtocolError("Mem0 MCP response is missing a tool result")

    text = _content_text(result)
    if result.get("isError"):
        raise McpToolError(text or "Mem0 MCP tool call failed")

    structured = result.get("structuredContent")
    if structured is not None:
        return structured
    if not text:
        return result

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class McpClient:
    """Calls Mem0 tools through one configured Streamable HTTP endpoint."""

    def __init__(self, url: str):
        self.url = _validate_url(url.strip())

    @classmethod
    def from_environment(cls, manifest_path: str | Path | None = None) -> "McpClient":
        path = Path(manifest_path) if manifest_path is not None else DEFAULT_MANIFEST_PATH
        url = os.environ.get("MEM0_MCP_URL", "").strip() or _manifest_url(path)
        if not url:
            raise McpConfigurationError(
                "Mem0 MCP endpoint is not configured; set MEM0_MCP_URL or provide .codex-mcp.json"
            )
        return cls(url)

    def call_tool(self, name: str, arguments: dict[str, Any], timeout: int = DEFAULT_TIMEOUT) -> Any:
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            self.url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _unwrap_tool_result(_decode_json_rpc(response.read()))


def call_tool(name: str, arguments: dict[str, Any], timeout: int = DEFAULT_TIMEOUT) -> Any:
    """Call a Mem0 MCP tool using the configured lifecycle-hook endpoint."""
    return McpClient.from_environment().call_tool(name, arguments, timeout=timeout)
