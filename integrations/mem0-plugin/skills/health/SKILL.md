---
name: health
description: Diagnoses the self-hosted Mem0 MCP endpoint, identity scope, tool connectivity, lifecycle-hook state, and project-scoped read/write/delete behavior. Use when memory operations fail, searches are unexpectedly empty, hooks stop injecting context, or after changing endpoint configuration.
---

# Self-hosted Mem0 health check

Run every standard check and show one summary. Do not request or inspect `MEM0_API_KEY`; this plugin does not use it.

## 1. Endpoint

Resolve the lifecycle endpoint:

```bash
SCRIPT_DIR="${CLAUDE_PLUGIN_ROOT:-${CODEX_PLUGIN_ROOT:-${CURSOR_PLUGIN_ROOT:-}}}/scripts"
PYTHONPATH="$SCRIPT_DIR" python3 -c 'from mcp_client import McpClient; print(McpClient.from_environment().url)'
```

Pass when it is a valid HTTP(S) URL. Warn when `MEM0_MCP_URL` overrides the manifest and remind the user that the editor MCP registration must match.

## 2. Identity

Resolve identity through `_identity.sh`:

```bash
source "$SCRIPT_DIR/_identity.sh" 2>/dev/null
echo "user_id=${MEM0_RESOLVED_USER_ID:-}"
echo "project_id=${MEM0_PROJECT_ID:-}"
echo "branch=${MEM0_BRANCH:-}"
```

Pass when all values are non-empty. Warn when project or branch is `unknown`.

## 3. Read connectivity

Call `search_memories` with top-level `user_id`, top-level `app_id`, and matching structured filters:

```json
{
  "query": "health check",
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

Pass on any successful response, including zero results. Record latency when available.

## 4. Write and cleanup

Create one disposable probe:

```json
{
  "text": "Health check probe — safe to delete.",
  "user_id": "<user_id>",
  "app_id": "<project_id>",
  "metadata": {"type": "health_check", "probe": true},
  "infer": false
}
```

If `add_memory` returns an `event_id`, call `get_event_status` and extract the created memory ID. Otherwise search for the exact probe with the same top-level identity and matching project filters. Delete only the probe with `delete_memory`, then verify it is absent.

Pass only when write and cleanup both succeed. Never bulk-delete during a health check.

## 5. Lifecycle tracker

Check the current session tracker:

```bash
STATS_FILE="/tmp/mem0_session_stats_${USER}.json"
if [ -f "$STATS_FILE" ] && python3 -c "import json; json.load(open('$STATS_FILE'))" 2>/dev/null; then
  echo OK
else
  echo FAIL
fi
```

Warn, rather than fail connectivity, when the tracker is missing; the current client may not have lifecycle hooks installed or fired yet.

## Display

```text
## mem0 health

PASS  Endpoint          https://frank.flamingo-yo.ts.net:8890/mcp
PASS  Identity          user=<user>, project=<project>, branch=<branch>
PASS  MCP Read          <latency or connected>
PASS  Write/Cleanup     probe created and deleted
PASS  Session Tracker   stats file active

All checks passed.
```

For failures, add precise remediation: align endpoint registrations, restart the client to reload plugin manifests, install hooks, or show the MCP transport error.

## Deep mode

With `--deep`, call `get_memories` for the same user/app scope with `page_size=200`, then report:

- likely duplicates within the same `metadata.type`;
- `session_state` or `compact_summary` memories older than 90 days;
- memories with `metadata.confidence < 0.5`;
- likely contradictions about the same topic;
- memories missing `metadata.type`.

Do not mutate these memories in health mode. Recommend `mem0:dream` for consolidation or `mem0:forget` for user-confirmed deletion.
