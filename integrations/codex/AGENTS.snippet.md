## Robotics programme record (ettle)

This repository keeps its robotics project record with
[ettle](https://github.com/darg-labs/ettle): for each project of the programme
(subsystems and the integration work that joins them), requirements, interfaces
between subsystems, BOM parts, robots, calibrations, firmware, hazards, safety
cases, test runs, datasets, models and evidence, plus go/no-go gates between
phases, some of which span projects.

- Ask ettle, do not guess. Before saying a project is ready for a phase, run
  `ettle gate check <project> --to <phase> --json` (or the `gate_check` MCP
  tool) and report every missing item it lists, in every project.
- `ettle status <project> --json` says where a project is and what needs
  attention; `ettle status --all --json` (MCP `programme_status`) covers every
  project, the interfaces and the gates that span projects.
- `ettle query <project> <kind> --where field=value --json` and
  `ettle show <project> <kind>:<id> --json` read the record.
- Pull in source changes with `ettle sync <project> --json`. Connectors only read
  their sources.
- To bring in what you read with your own connectors (Jira, Drive, Confluence,
  GitHub, Slack), map it to ettle kinds without inventing fields and call the
  `propose_batch` MCP tool with the source, or write the records to a file and
  run `ettle import <project> --file records.json --json`. Recipes:
  `docs/agent-connectors.md` in the ettle repository.
- Do not edit `projects/*/events.jsonl`, `proposals.jsonl` or `audit.jsonl` by
  hand, and do not record facts with `ettle record`. Propose them instead with
  the `propose_*` MCP tools or `ettle import`, and tell the user the proposal id.
- Never run `ettle proposals approve` or `ettle proposals reject`, and never
  record a gate decision: those are for people.
- Commands print a JSON envelope with `--json`: `{"ok": true, "data": ...}` or
  `{"ok": false, "error": {"code": ...}}`.
