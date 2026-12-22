# Imports from the team's Jira project

The fleet-operations team tracks its work in a (fictional) Jira project, `OPS`.
ettle has no Jira connector of its own here: a coding agent read the project with
its Jira connector and followed the recipe in
[docs/agent-connectors.md](../../../../../docs/agent-connectors.md):

- `jira-search-<date>.json`: what the agent's Jira connector returned (a JQL
  search, `project = OPS`), kept so the mapping can be checked;
- `jira-ops-<date>.records.json`: the records the agent mapped from it, with the
  source block, exactly as it passed them to the `propose_batch` MCP tool. The
  same file works with `ettle import fleet-ops --file <it>`.

Mapping used: issue type Requirement becomes a `requirement` (MoSCoW field to
`priority`, Verification field to `verification`, status Approved to
`approved`); every other type becomes an `issue` (Done to `closed`, anything else
`open`; `blocked` from the label or the Blocked status). Nothing else is filled
in.

Both batches were proposed by the agent and approved by a person. The second
read, on 1 March, found one change (OPS-11 became blocked), so its proposal held
one record: the other four matched the record already and were dropped.
