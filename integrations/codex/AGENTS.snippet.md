## Robotics project state (ettle)

This repository keeps its robotics project record with
[ettle](https://github.com/darg-labs/ettle): requirements, BOM parts, robots,
calibrations, firmware, hazards, safety cases, test runs, datasets, models and
evidence, plus go/no-go gates between phases.

- Ask ettle, do not guess. Before saying a project is ready for a phase, run
  `ettle gate check <project> --to <phase> --json` (or the `gate_check` MCP
  tool) and report every missing item it lists.
- `ettle status <project> --json` says where a project is and what needs attention.
- `ettle query <project> <kind> --where field=value --json` and
  `ettle show <project> <kind>:<id> --json` read the record.
- Pull in source changes with `ettle sync <project> --json`. Connectors only read
  their sources.
- Do not edit `projects/*/events.jsonl`, `proposals.jsonl` or `audit.jsonl` by
  hand, and do not record facts with `ettle record`. Propose them instead with
  the `propose_record`, `propose_gate_decision` or `propose_waiver` MCP tools,
  and tell the user the proposal id.
- Never run `ettle proposals approve` or `ettle proposals reject`, and never
  record a gate decision: those are for people.
- Commands print a JSON envelope with `--json`: `{"ok": true, "data": ...}` or
  `{"ok": false, "error": {"code": ...}}`.
