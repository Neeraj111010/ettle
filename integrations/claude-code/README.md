# ettle for Claude Code

This folder is the Claude Code plugin for [ettle](../../README.md). It adds:

- the `ettle` MCP server (`ettle mcp`, stdio): read tools such as `status`,
  `gate_check`, `query` and `programme_status` (every project at once), plus
  propose-only write tools, among them `propose_batch` for records Claude read
  with its other connectors (Jira, Google Drive, Confluence, GitHub, Slack) and
  `propose_import` for worldir and graith outputs;
- the `ettle` Agent Skill, which tells Claude when and how to use them, and how
  to map what it reads elsewhere into ettle records without inventing fields
  (more in [docs/agent-connectors.md](../../docs/agent-connectors.md)).

The `ettle` command must be on your `PATH` first (see the main README). Then:

```
/plugin install ettle --marketplace darg-labs/ettle
```

or, from a shell: `claude plugin marketplace add darg-labs/ettle` and
`claude plugin install ettle@ettle`.

Agents can only propose changes. To stop Claude approving its own proposals
from a shell, add this to your project's `.claude/settings.json`:

```json
{ "permissions": { "deny": ["Bash(ettle proposals approve:*)", "Bash(ettle proposals reject:*)",
                            "Bash(ettle gate decide:*)", "Bash(ettle gate waive:*)", "Bash(ettle record:*)"] } }
```

Without the plugin, `ettle install-skill` copies the skill into
`.claude/skills/ettle/`, and `claude mcp add ettle -- ettle mcp` adds the server.
