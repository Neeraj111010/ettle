---
name: ettle
description: >-
  Read and check a robotics programme's project and system-integration record
  with ettle: requirements, interfaces between subsystems, BOM and procurement,
  robots, calibrations, firmware, hazards, safety cases, sim/bench/field test
  runs, datasets, models and evidence, and go/no-go gates, including gates that
  span projects. Use when asked where a robotics project or programme stands,
  what is blocked, whether a gate passes ("can we start the system field
  test?"), what evidence is missing, or to bring in requirements, issues,
  documents, BOMs or decisions read from Jira, Drive, Confluence, GitHub or
  Slack (as a proposal for a person to approve).
license: MIT OR Apache-2.0
---

# ettle: the record of a robotics programme

ettle keeps a typed, append-only record of each project of a robotics programme
(subsystems and the integration work that joins them) in the repository, and
checks go/no-go gates against it, across projects where a gate says so. You
read it and propose changes; people approve them.

## Rules

- **Check, do not guess.** Never say a gate passes, or a project is ready for a
  phase, without running a gate check. Quote the missing items it returns,
  including those in other projects.
- **Propose, do not write.** You cannot change the record. Use the
  `propose_record`, `propose_batch`, `propose_import`, `propose_gate_decision`
  or `propose_waiver` MCP tools, and give the user the proposal id and the
  commands it returns.
- **Never approve.** Do not run `ettle proposals approve|reject`,
  `ettle gate decide`, `ettle gate waive` or `ettle record`, and do not edit
  `projects/*/*.jsonl`. Those are for people.
- **Never invent fields** when importing: map only what the source states, and
  cite the source.
- Always pass `--json` to the CLI and read the envelope:
  `{"ok": true, "data": ...}` or `{"ok": false, "error": {"code", "message"}}`.

## Find your way

| Question | MCP tool | CLI |
|---|---|---|
| Where is the whole programme? | `programme_status` | `ettle status --all --json` |
| Which projects, which phase? | `projects` | `ettle projects --json` |
| Where is one project, what needs attention? | `status` | `ettle status <p> --json` |
| Can we start the system field test? | `gate_check` with `to_phase: field` on the integration project | `ettle gate check <p> --to field --json` |
| Which gates exist? | `gates` | `ettle gate list <p> --json` |
| Which interfaces are not verified? | `query` kind `interface`, where `{"status": {"ne": "verified"}}` | `ettle query <p> interface --json` |
| Open high hazards? | `query` kind `hazard`, where `{"severity": "high", "status": "open"}` | `ettle query <p> hazard --where severity=high --where status=open --json` |
| One object, its history and source | `show` with `ref: hazard:HAZ-04` | `ettle show <p> hazard:HAZ-04 --json` |
| Recent changes | `log` | `ettle log <p> --json` |
| Field names of a kind | `schema` | `ettle schema test_run --json` |

References are written `kind:id` (`requirement:REQ-03`, `interface:IF-02`), and
`project/kind:id` for an object in another project of the same workspace
(`cell-hardware/test_run:BEN-C03`).

## Reading a gate check

Each item has `passed`, a one-line `summary` and, when it fails, `missing`: one
entry per gap (`what`), sometimes with `near_misses` that say which condition
an object failed (for example `valid_until is 2027-01-31, needs on or after
2027-03-01`). For an item that looks at other projects, each `missing` entry is
a project, and its `near_misses` are that project's blocking items. `waived`
items carry who waived them and why. Report the `blocking` items first;
`advisory_failing` items do not block the gate.

## Proposing a record

To record a passing sim test with its evidence:

```json
{"project": "kerbside-pilot", "kind": "test_run", "id": "SIM-021",
 "fields": {"stage": "sim", "result": "pass", "requirements": ["REQ-07"],
            "evidence": ["reports/sim-021.html"], "run_on": "2027-02-27"},
 "rationale": "Kerb-drop scenario suite passed in CI run 4182; report attached."}
```

The tool returns a proposal id and the command a person runs to approve it.
Field names and allowed values are in `schema`. Policy (`policy.yaml`) decides
which kinds you may propose; a refusal explains why.

## Bringing in what you read with your own connectors

When the facts live in Jira, Drive, Confluence, GitHub, a spreadsheet or Slack,
read them with the connector you already have, then:

1. **Map** each item to an ettle record `{kind, id, fields, source_uri}` with
   the recipe below. `id` comes from the source. Map only what the source
   states; leave a field out rather than guess. Use only allowed values
   (`schema` lists them).
2. **Cite**: a `source` block `{connector, uri, retrieved_at}`: what you read
   with, what you read (a URL, query or id) and when (ISO 8601).
3. **Dry run**: `propose_batch` with `"dry_run": true`; fix every problem it lists.
4. **Propose**: `propose_batch` (one batch per project per read). Unchanged
   records are dropped; if nothing changed, nothing is queued.
5. **Report**: what you read, how many records were proposed and unchanged, the
   proposal id, and `ettle proposals show <project> <id>` for the reviewer.

Recipes (details in `docs/agent-connectors.md` in the ettle repository):

- **Jira or GitHub issues.** Type Requirement to `requirement` (`text` from the
  description; `priority` only from a MoSCoW field, never from the tracker's
  priority; `verification` only analysis, inspection, demo, sim, bench, field;
  `status` only draft, approved, verified, dropped). Type Hazard or a `hazard`
  label to `hazard` (`severity` low to critical). Everything else to `issue`:
  `state` `closed` if done else `open`, `labels`, `blocked` if a label or status
  says so, `url`, `repo` (`jira:KEY` or `owner/name`), `number`, `updated_at`.
  Ids: the Jira key, or `GH-<number>`. No assignees or comments.
- **Drive or Confluence documents.** Each document to a `document`
  (`gdrive-<file id>` or `confluence-<page id>`, `title`, `url`). A table with an
  id column: one record per row of the kind it holds (requirements, hazards,
  interfaces), cells mapped by header meaning, `doc` set to the document. An
  interface table: `a`, `b` (project slugs), `exchanges` (one per signal or
  load), `type`, `status`, `owner`, `spec`. Prose: only the document.
- **Spreadsheets (BOM).** One `part` per row: Part No to `id`, `description`,
  `qty`, `supplier`, lead time to `lead_time_days` (weeks times 7), status words
  to not_ordered, quoted, ordered, shipped, received or cancelled, dates as
  YYYY-MM-DD.
- **Chat threads.** A decision agreed in a thread to one `evidence` record,
  `type: decision`, its words as `title`, the permalink as `uri`, the agreeing
  message's date as `recorded_on`, and `supports` only the references the thread
  names. Issues mentioned in chat are read from the tracker, not created from chat.

worldir and graith outputs need no mapping: pass them to `propose_import` with
`format: worldir` (cell requirements, DFM findings) or `format: graith`
(evaluation receipts; give `options.pass_if`, e.g.
`{"violation_pct": {"lte": 0}}`, for a pass or fail).
