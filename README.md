<p align="center"><img src="docs/assets/banner.svg" alt="ettle: robotics project state in your git repository, with go/no-go gates checked against recorded evidence. A robot moves along the lifecycle from requirements through build and bench; the gate into field testing holds while its evidence checklist is incomplete." width="100%"></p>

**Robotics project lifecycle as code: requirements, BOM, tests, hazards, calibrations and go/no-go gates in your git repo, checkable by you or your coding agent.**

[![CI](https://github.com/darg-labs/ettle/actions/workflows/ci.yml/badge.svg)](https://github.com/darg-labs/ettle/actions/workflows/ci.yml)
[![Licence: MIT OR Apache-2.0](https://img.shields.io/badge/licence-MIT%20OR%20Apache--2.0-blue.svg)](#licence)
[![Latest release](https://img.shields.io/github/v/release/darg-labs/ettle?include_prereleases&sort=semver)](https://github.com/darg-labs/ettle/releases)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/darg-labs/ettle/badge)](https://scorecard.dev/viewer/?uri=github.com/darg-labs/ettle)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

[Quickstart](#quickstart) · [What doesn't work yet](#what-doesnt-work-yet) · [Roadmap](ROADMAP.md) · [Design](docs/design.md) · [Contributing](CONTRIBUTING.md) · [Discussions](https://github.com/orgs/darg-labs/discussions)

## At a glance

- **What it is:** a typed, append-only record of a robotics project, kept in
  the repository: requirements, BOM parts and procurement, robots, firmware,
  calibrations, hazards, safety cases, sim/bench/field test runs, datasets,
  models and evidence. Connectors read it from a docs folder, CSVs, a BOM and
  GitHub issues; nothing writes back to them.
- **What it answers:** where each project is, what is blocked, and whether a
  go/no-go gate passes. "Can we start field testing?" gets a list of every
  missing item, not a yes or no.
- **Who it is for:** small robotics teams and labs who want their release gates
  checked against evidence, and coding agents (Claude Code, Codex) working in
  the same repository, through a JSON CLI, an MCP server and an Agent Skill.
- **Honest limits:** v0. Nothing is measured yet, so there is no CLAIMS file. Agents can
  only propose changes; a person approves each one. Gate templates are
  checklists for your own process, not certification.

## Quickstart

```bash
git clone https://github.com/darg-labs/ettle && cd ettle
pip install -e .
ettle --root examples/delivery-pilot gate check kerbside-pilot --to field
```

The example is a fictional pilot of three pavement delivery robots, frozen on
1 March 2027. Its field-test gate does not pass yet, and ettle says why:

```
field-test (bench -> field): NOT YET  as of 2027-03-01
  Start supervised field testing
  [NO ] The safety case covering field operation is approved
        ~ safety_case:SC-01: status is in_review, needs approved
  [NO ] No high or critical hazard is still open
        - resolve hazard:HAZ-04 (Kerb drop not detected at dusk; robot tips over)
  [NO ] Every robot has an in-date, passing IMU calibration
        - robot:kp-03 needs 1 calibration with type=imu, result=pass, valid_until >= 2027-03-01; has 0
            calibration:CAL-105: valid_until is 2027-02-14, needs on or after 2027-03-01
  [ok ] Every robot has an in-date, passing camera calibration
  [NO ] Every must-have requirement verified on the bench has a passing bench test with evidence
        - requirement:REQ-03 needs 1 test_run with stage=bench, result=pass, evidence present; has 0
            test_run:BEN-032: result is fail, needs pass
  [NO ] Every must-have requirement verified in sim has a passing sim test with evidence
        - requirement:REQ-07 needs 1 test_run with stage=sim, result=pass, evidence present; has 0
            test_run:SIM-020: evidence is empty
  [adv] All robots run the same main firmware
        - robot:kp-03 has firmware.main=1.4.1; most have 1.5.0
```

(abridged). Try `ettle --root examples/delivery-pilot status kerbside-pilot`
for the whole picture, including a late part, a blocked issue and a go
decision on an earlier gate that no longer holds. Add `--json` to any command
for machine-readable output.

## Use it in your repository

```bash
ettle init                         # ettle.yaml, policy.yaml, an AGENTS.md section
ettle new arm-cell                 # projects/arm-cell/ with a gate template
# point projects/arm-cell/project.yaml at your docs folder, BOM, CSVs and tracker
ettle sync arm-cell                # read the sources; write only what changed
ettle status arm-cell              # phase, next gate, what needs attention
ettle gate check arm-cell --exit-code   # exit 7 if the next gate does not pass (for CI)
```

A project's sources are listed in its `project.yaml`:

```yaml
name: Kerbside delivery pilot
phase: requirements          # where it started; go decisions move it on
gates: gates.yaml
sources:
  - {name: docs, type: docs, path: docs}              # markdown: front matter and tables
  - {name: bom, type: bom, path: bom.csv}             # Part No, Qty, Vendor, Lead time (weeks), ...
  - {name: calibrations, type: csv, kind: calibration, path: calibrations.csv}
  - {name: tracker, type: github, repo: your-org/your-robot, kind_labels: {hazard: hazard}}
```

People record facts that have no other home directly
(`ettle record arm-cell calibration CAL-7 --set robot=arm-1 --set type=imu ...`),
decide gates (`ettle gate decide arm-cell bench-start --decision go --by lead`,
refused while the gate fails) and waive what may be waived, with a reason and
an expiry (`ettle gate waive ...`).

## How it works

```
 docs/ *.md ─┐
 bom.csv ────┤  connectors      events.jsonl          fold            snapshot
 *.csv ──────┼─(read-only)──▶  (append-only, ──▶  objects by  ──▶  phase, attention,
 GitHub ─────┘                  in git or grite)   kind, LWW        gate results
                                      ▲
            people: record, decide ───┤
            agents: propose ─▶ person approves
```

- **One log.** Everything is an `Event`: `upsert` fields of an object, `retire`
  it, or `decide` a gate. State is a fold of the log in `(ts, id)` order, so
  every clone computes the same state however git merged the lines.
- **Typed objects.** Fourteen lifecycle kinds with pydantic schemas, exported to
  [`schema/`](schema) as JSON Schema. Extra fields and new kinds are allowed.
- **Gates in YAML.** Five checks (`exists`, `none`, `all`, `each`, `uniform`)
  over small conditions, with dates relative to `$as_of`. Items can be
  advisory, and can be marked as never waivable. See the
  [design](docs/design.md#7-gates) and the shipped
  [template](src/ettle/templates/gates/mobile-robot-pilot.yaml).
- **Two stores.** JSON Lines files in the project folder (the default;
  reviewable in pull requests, merged with git's union driver), or
  [grite](https://github.com/tokenshore/grite)'s write-ahead log in
  `refs/grite/*` (crash-safe, CRDT merge, clean working tree). Set
  `store: grite` in `ettle.yaml`.
- **Work items.** `ettle work sync <project>` files each missing gate item as a
  grite issue (`ettle:gap`), updates it as the gap changes and closes it when the
  item passes, so agents and people can claim the work with grite.

<details>
<summary>Lifecycle kinds</summary>

| kind | key fields |
|---|---|
| `requirement` | `priority`, `verification` (analysis, inspection, demo, sim, bench, field), `status` |
| `part` | `qty`, `supplier`, `lead_time_days`, `status`, `ordered_on`, `eta`, `needed_by`, `critical` |
| `robot` | `serial`, `platform`, `hw_revision`, `firmware` (component to version), `status`, `site` |
| `calibration` | `robot`, `type`, `performed_on`, `valid_until`, `result`, `artifact` |
| `firmware_release` | `component`, `version`, `released_on`, `sha256`, `status` |
| `hazard` | `severity`, `likelihood`, `mitigation`, `status`, `mitigated_by` |
| `safety_case` | `scope`, `version`, `status`, `approved_by`, `hazards`, `evidence` |
| `test_run` | `stage` (sim, bench, field), `requirements`, `robot`, `result`, `run_on`, `evidence`, `dataset`, `model`, `firmware` |
| `dataset` | `version`, `uri`, `sha256`, `licence`, `robots` |
| `model` | `version`, `uri`, `datasets`, `metrics`, `status` |
| `evidence` | `type` (report, log, video, review, shield_report, site_survey, ...), `uri`, `supports` |
| `issue` | `repo`, `number`, `state`, `labels`, `blocked` |
| `document` | `path`, `sha256` |
| `waiver` | `gate`, `item`, `reason`, `by`, `expires_on` |

</details>

<details>
<summary>All commands</summary>

| command | does |
|---|---|
| `ettle init [dir] [--store jsonl\|grite]` | create a workspace and an `AGENTS.md` section |
| `ettle new <slug>` | create a project from a gate template |
| `ettle projects` | list projects, phases and next gates |
| `ettle sync <project> [--source NAME] [--dry-run]` | run the connectors |
| `ettle status <project> [--as-of DATE] [--write]` | the snapshot; `--write` saves `state/snapshot.{json,md}` |
| `ettle gate list\|check\|decide\|waive\|verify ...` | gates |
| `ettle query <project> <kind> [--where f=v ...]` | find objects |
| `ettle show <project> <kind:id>` | one object, its history and what references it |
| `ettle log <project>` | recent events |
| `ettle record <project> <kind> <id> --set f=v ...` | record a fact (people) |
| `ettle proposals list\|approve\|reject ...` | the agent proposal queue (approve and reject need a terminal) |
| `ettle audit verify <project>` | check the hash-chained audit log |
| `ettle doctor [project]` | store, schema, reference, gate and audit checks |
| `ettle work sync <project> [gate]` | gate gaps as grite work items |
| `ettle schema [kind] [--out DIR]` | JSON Schema |
| `ettle install-skill` | copy the Agent Skill to `.claude/skills/ettle/` |
| `ettle mcp [--read-only]` | the MCP server on stdio |

Every command takes `--json` and `--root`. JSON output is an envelope,
`{"schema_version": 1, "ok": true, "data": ...}`, and errors carry stable codes
and exit codes (2 invalid arguments, 3 not found, 4 conflict or refused by
policy, 5 environment), the same contract as grite's CLI.

</details>

## With coding agents

ettle is meant to be called mid-task by an agent: "can we start field
testing?" is one `gate_check` call that returns every missing item.

**Claude Code:**

```
/plugin install ettle --marketplace darg-labs/ettle
```

The plugin ([`integrations/claude-code`](integrations/claude-code)) adds the
MCP server and the Agent Skill. Or set it up by hand:
`claude mcp add ettle -- ettle mcp` and `ettle install-skill`.

**Codex:** add `[mcp_servers.ettle]` with `command = "ettle"` and
`args = ["mcp"]` to `~/.codex/config.toml`; `ettle init` writes the
instructions into your `AGENTS.md`. See [`integrations/codex`](integrations/codex).

**MCP tools.** Read: `projects`, `status`, `gate_check`, `gates`, `query`,
`show`, `log`, `schema`, `proposals`. Write, propose-only:
`propose_record`, `propose_gate_decision`, `propose_waiver`.

**Agents propose; people decide.** An agent's write becomes a proposal. A
person approves it with `ettle proposals approve <project> <id> --by <handle>`,
which needs an interactive terminal and a different name from the proposer, and
which refuses a "go" on a gate that does not pass. `policy.yaml` sets which
kinds agents may propose (not safety cases or waivers by default) and has a
kill switch. Every attempt, allowed or refused, goes into a hash-chained audit
log. There is no automatic approval tier.

## Related projects

- [haud](https://github.com/darg-labs/haud): a safety shield for robot
  policies. Its reports of blocked actions fit ettle as `shield_report`
  evidence for hazards and safety cases.
- [waremax](https://github.com/darg-labs/waremax): warehouse robot simulator;
  seeded runs make good `sim` test runs for fleet projects.
- [rus](https://github.com/darg-labs/rus): robotics runtime whose
  shield-checked plans give bench and field evidence.
- [grite](https://github.com/tokenshore/grite) (store backend and work items),
  [brat](https://github.com/tokenshore/brat) (the grite label conventions),
  [mpl](https://github.com/tokenshore/mpl) (the contracts-and-audit pattern for
  agent writes) and [ormai](https://github.com/neul-labs/ormai) (the pattern for
  scoped agent reads). How each is used is in the [design](docs/design.md#10-related-tools).

## What doesn't work yet

- The GitHub connector is tested against saved responses and a mocked `gh`, not
  against a live repository in CI.
- No GitLab, Jira-compatible export, Google Drive or test-rig (JUnit, ROS 2 bag)
  connectors yet.
- One gate template (a small mobile-robot pilot). Templates shaped after
  industrial and service-robot safety standards are planned.
- The grite backend starts one grite process per record, so a first sync of a
  large project is slow.
- Approval is CLI-only. No web view, no notifications.
- On Windows the jsonl store has no file lock, so concurrent writers are unsafe.
- Handles in decisions and approvals are not verified identities unless the
  grite backend is used with signed actors.
- The MCP server has been exercised by its tests and by hand, not yet run behind
  an mpl proxy.
- Not on PyPI or Homebrew yet; the Homebrew formula in
  [`packaging/homebrew`](packaging/homebrew/ettle.rb) is a draft.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [roadmap](ROADMAP.md).
Small, well-scoped tasks are labelled
[good first issue](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).
All Darg Labs work is on the [roadmap board](https://github.com/orgs/darg-labs/projects/1);
ask questions in [Discussions](https://github.com/orgs/darg-labs/discussions) or
the [track threads](https://github.com/orgs/darg-labs/discussions/9).

## Licence

MIT OR Apache-2.0, at your option: [LICENSE-MIT](LICENSE-MIT),
[LICENSE-APACHE](LICENSE-APACHE). Copyright the Darg Labs contributors.

<sub>A Darg Labs project · Scotland, UK · <a href="https://github.com/darg-labs">github.com/darg-labs</a></sub>
