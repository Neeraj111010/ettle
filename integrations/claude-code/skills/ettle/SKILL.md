---
name: ettle
description: >-
  Read and check a robotics project's lifecycle record with ettle: requirements,
  BOM and procurement, robots, calibrations, firmware, hazards, safety cases,
  sim/bench/field test runs, datasets, models and evidence, and go/no-go gates.
  Use when asked where a robotics project stands, what is blocked, whether a
  gate passes ("can we start field testing?"), what evidence is missing, or to
  record a test result, calibration or hazard (as a proposal for a person to
  approve).
license: MIT OR Apache-2.0
---

# ettle: robotics project state

ettle keeps a typed, append-only record of a robotics project in the repository
and checks go/no-go gates against it. You read it and propose changes; people
approve them.

## Rules

- **Check, do not guess.** Never say a gate passes, or a project is ready for a
  phase, without running a gate check. Quote the missing items it returns.
- **Propose, do not write.** You cannot change the record. Use the
  `propose_record`, `propose_gate_decision` or `propose_waiver` MCP tools, and
  give the user the proposal id and the approve command it returns.
- **Never approve.** Do not run `ettle proposals approve|reject`,
  `ettle gate decide`, `ettle gate waive` or `ettle record`, and do not edit
  `projects/*/*.jsonl`. Those are for people.
- Always pass `--json` to the CLI and read the envelope:
  `{"ok": true, "data": ...}` or `{"ok": false, "error": {"code", "message"}}`.

## Find your way

| Question | MCP tool | CLI |
|---|---|---|
| Which projects, which phase? | `projects` | `ettle projects --json` |
| Where is it, what needs attention? | `status` | `ettle status <p> --json` |
| Can we start field testing? | `gate_check` with `to_phase: field` | `ettle gate check <p> --to field --json` |
| Which gates exist? | `gates` | `ettle gate list <p> --json` |
| Open high hazards? | `query` kind `hazard`, where `{"severity": "high", "status": "open"}` | `ettle query <p> hazard --where severity=high --where status=open --json` |
| One object and its history | `show` with `ref: hazard:HAZ-04` | `ettle show <p> hazard:HAZ-04 --json` |
| Recent changes | `log` | `ettle log <p> --json` |
| Field names of a kind | `schema` | `ettle schema test_run --json` |

References are written `kind:id`, for example `requirement:REQ-03`,
`robot:kp-02`, `test_run:SIM-014`.

## Reading a gate check

Each item has `passed`, a one-line `summary` and, when it fails, `missing`: one
entry per gap (`what`), sometimes with `near_misses` that say which condition
an object failed (for example `valid_until is 2027-01-31, needs on or after
2027-03-01`). `waived` items carry who waived them and why. Report the
`blocking` items first; `advisory_failing` items do not block the gate.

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
