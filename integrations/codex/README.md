# ettle for Codex

Codex reads `AGENTS.md` and talks to MCP servers listed in `~/.codex/config.toml`.

1. Install `ettle` so it is on your `PATH` (see the main README).
2. Add the server to `~/.codex/config.toml`:

   ```toml
   [mcp_servers.ettle]
   command = "ettle"
   args = ["mcp"]
   # read-only: args = ["mcp", "--read-only"]
   ```

3. Tell Codex about the project record. Either run `ettle init` in your
   repository (it adds an ettle section to `AGENTS.md` between
   `<!-- ettle:begin -->` and `<!-- ettle:end -->` markers and keeps it up to
   date on later runs), or paste [`AGENTS.snippet.md`](AGENTS.snippet.md) into
   your `AGENTS.md` yourself.

Codex can then answer "can we start field testing?" with the `gate_check` tool,
or with `ettle gate check <project> --to field --json` in a shell, and "where is
the whole programme?" with `programme_status` or `ettle status --all --json`.
Records Codex reads with its other MCP servers go in through `propose_batch`
(or `ettle import <project> --file records.jsonl`), with their source; see
[docs/agent-connectors.md](../../docs/agent-connectors.md).

Agents can only propose changes. Approval (`ettle proposals approve`) needs an
interactive terminal, so a sandboxed Codex run cannot approve its own proposals
unless someone sets `ETTLE_APPROVE_NONINTERACTIVE=1` for it. Do not.
