# Self-hosted Mem0 plugin

This fork gives Codex, Claude Code, Cursor, Kimi, and Antigravity persistent memory through the self-hosted MCP server at:

```text
https://frank.flamingo-yo.ts.net:8890/mcp
```

The MCP tools and every automatic lifecycle hook use that server. No `MEM0_API_KEY` is required or sent.

## Install in Codex

From a local checkout:

```bash
codex plugin marketplace add ~/Projects/mem0-self-hosted
codex plugin add mem0@mem0-plugins
```

After the fork has been pushed to GitHub, use the repository as the marketplace source:

```bash
codex plugin marketplace add chrishayen/mem0
codex plugin add mem0@mem0-plugins
```

The plugin manifest registers the MCP server. Do not keep a second plugin-provided `mem0` registration. A user-level Codex override is valid when you intentionally want to replace the bundled registration:

```toml
[mcp_servers.mem0]
url = "https://frank.flamingo-yo.ts.net:8890/mcp"
```

Install the lifecycle hooks once:

```bash
python3 integrations/mem0-plugin/scripts/install_codex_hooks.py
```

Ensure hooks are enabled in `~/.codex/config.toml`, then restart Codex:

```toml
[features]
codex_hooks = true
```

The hook installer is idempotent and preserves unrelated hooks. To remove only the Mem0 hook entries:

```bash
python3 integrations/mem0-plugin/scripts/install_codex_hooks.py --uninstall
```

## Endpoint configuration

The editor manifests contain the concrete self-hosted URL because Codex MCP configuration accepts a literal `url`; it only supports environment indirection for authentication headers and tokens.

Lifecycle hooks read the Codex manifest by default. To test them against another MCP server, set:

```bash
export MEM0_MCP_URL="https://memory.example.com/mcp"
```

`MEM0_MCP_URL` overrides the hook transport only. Update the editor's MCP registration to the same URL so interactive tools and lifecycle hooks cannot diverge.

This fork deliberately does not fall back to Mem0 Cloud. If neither `MEM0_MCP_URL` nor a valid `.codex-mcp.json` URL exists, hook memory calls fail closed.

## Lifecycle behavior

The hooks use MCP JSON-RPC `tools/call` requests for all memory traffic:

| Event | Behavior |
|---|---|
| `SessionStart` | Loads project identity, memory count, recent activity, and project files |
| `UserPromptSubmit` | Retrieves relevant memories and periodically captures substantial exchanges |
| `PreToolUse: Read` | Retrieves prior context for larger files |
| `PostToolUse: Bash` | Retrieves prior fixes for detected errors |
| `PreCompact` | Stores a scoped session-state snapshot |
| `Stop` | Stores the latest structured session summary |

Every search and write carries `user_id` and top-level `app_id`; project filters contain both fields as well.

## MCP tools

Frank currently exposes:

- `add_memory`
- `search_memories`
- `get_memories`
- `get_memory`
- `update_memory`
- `delete_memory`
- `delete_all_memories`
- `list_entities`
- `delete_entities`
- `get_event_status`
- `list_events`

## Verify

Run the plugin suite:

```bash
make test
```

Run the development target with hook debug output enabled:

```bash
make dev
```

From the repository root, `make dev` delegates to this plugin target.

For a live check, start a new Codex session and use `mem0:health`, then store and retrieve a disposable project-scoped memory.

## Other editors

The bundled `.mcp.json`, `.cursor-mcp.json`, `mcp_config.json`, and Kimi manifest all register the same unauthenticated self-hosted endpoint. Their lifecycle hooks share `scripts/mcp_client.py`, including JSON and Streamable HTTP SSE response handling.

## License

Apache-2.0
