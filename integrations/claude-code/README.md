# ettle for Claude Code

This folder is the Claude Code plugin for [ettle](../../README.md). It adds:

- the `ettle` MCP server (`ettle mcp`, stdio): read tools such as `status`,
  `gate_check` and `query`, plus propose-only write tools;
- the `ettle` Agent Skill, which tells Claude when and how to use them.

The `ettle` command must be on your `PATH` first (see the main README). Then:

```
/plugin install ettle --marketplace darg-labs/ettle
```

or, from a shell: `claude plugin marketplace add darg-labs/ettle` and
`claude plugin install ettle@ettle`. The repository is private for now, so
installing needs read access to it (`gh auth login && gh auth setup-git`).

Agents can only propose changes. To stop Claude approving its own proposals
from a shell, add this to your project's `.claude/settings.json`:

```json
{ "permissions": { "deny": ["Bash(ettle proposals approve:*)", "Bash(ettle proposals reject:*)",
                            "Bash(ettle gate decide:*)", "Bash(ettle gate waive:*)", "Bash(ettle record:*)"] } }
```

Without the plugin, `ettle install-skill` copies the skill into
`.claude/skills/ettle/`, and `claude mcp add ettle -- ettle mcp` adds the server.
