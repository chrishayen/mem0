---
name: onboard
description: Sets up the self-hosted Mem0 plugin for a project by verifying the MCP endpoint, identity scope, tool connectivity, and project-file import. Use on first run, after changing MEM0_MCP_URL or an editor MCP URL, or when lifecycle hooks resolve the wrong project.
---

# Self-hosted Mem0 onboarding

Complete these steps in order. Do not request or inspect `MEM0_API_KEY`; this plugin does not use it.

## 1. Verify endpoint configuration

Resolve the lifecycle-hook endpoint with the plugin client:

```bash
SCRIPT_DIR="${CLAUDE_PLUGIN_ROOT:-${CODEX_PLUGIN_ROOT:-${CURSOR_PLUGIN_ROOT:-}}}/scripts"
PYTHONPATH="$SCRIPT_DIR" python3 -c 'from mcp_client import McpClient; print(McpClient.from_environment().url)'
```

Expect `https://frank.flamingo-yo.ts.net:8890/mcp` unless `MEM0_MCP_URL` intentionally overrides it.

If resolution fails, set `MEM0_MCP_URL` or restore the plugin's `.codex-mcp.json`. Ensure the editor's interactive MCP registration uses the same URL; the environment override controls hooks only.

## 2. Verify MCP tools

Locate the Mem0 MCP tools. Tool names can be prefixed with `mcp__mem0__` or a plugin namespace.

Require at least:

- `add_memory`
- `search_memories`
- `get_memories`
- `delete_memory`

If they are missing, confirm the plugin is installed, inspect `/mcp`, and restart the client. Stop onboarding until the tools are available.

## 3. Resolve identity

Use the plugin resolver when available:

```bash
SCRIPT_DIR="${CLAUDE_PLUGIN_ROOT:-${CODEX_PLUGIN_ROOT:-${CURSOR_PLUGIN_ROOT:-}}}/scripts"
source "$SCRIPT_DIR/_identity.sh" 2>/dev/null
echo "user_id=${MEM0_RESOLVED_USER_ID:-}"
echo "project_id=${MEM0_PROJECT_ID:-}"
echo "branch=${MEM0_BRANCH:-}"
```

If the plugin root variable is absent, resolve `user_id` from `MEM0_USER_ID` or `$USER`, `project_id` from `MEM0_PROJECT_ID` or the git remote/repository name, and `branch` from git.

## 4. Verify scoped connectivity

Call `search_memories` with all of:

```json
{
  "query": "project setup",
  "user_id": "<user_id>",
  "app_id": "<project_id>",
  "filters": {
    "AND": [
      {"user_id": "<user_id>"},
      {"app_id": "<project_id>"}
    ]
  },
  "top_k": 1
}
```

An empty result is a successful connection. On error, report the endpoint and exact transport error without exposing environment secrets.

## 5. Import project files

Detect declarative project files:

```bash
for f in CLAUDE.md AGENTS.md .cursorrules .windsurfrules mem0.md; do
  [ -f "$f" ] && echo "FOUND: $f ($(wc -c < "$f") bytes)"
done || true
```

Run the idempotent importer in the foreground:

```bash
MEM0_DEBUG=1 MEM0_CWD="$PWD" python3 "$SCRIPT_DIR/auto_import.py"
```

Report imported, unchanged, or failed files. For a failure, include the MCP transport error and endpoint.

## 6. Summarize

Print:

```text
- Onboarding complete.
  endpoint:   <resolved MCP URL>
  user_id:    <user_id>
  project_id: <project_id> (app_id)
  branch:     <branch>
  files:      <found/imported summary>

Memory is active for this project. Lifecycle hooks search and write through the self-hosted MCP server.
```

Recommend `mem0:health` for a live write/read/delete probe and `mem0:tour` to inspect current project memories.
