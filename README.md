<p align="center"><img src="docs/assets/banner.svg" alt="ettle: the project and system-integration record of a robotics programme, with go/no-go gates checked across subsystems against recorded evidence. A robot moves along the lifecycle from requirements through build and bench; the gate into field testing holds while its evidence checklist is incomplete." width="100%"></p>

**The project and system-integration record of a robotics programme: requirements, interfaces between subsystems, hazards, calibrations, test evidence and release gates from every project, in one place in your git repo, with gates that can span projects. Checkable by you or your coding agent, and fed by the connectors your agent already has.**

[![CI](https://github.com/darg-labs/ettle/actions/workflows/ci.yml/badge.svg)](https://github.com/darg-labs/ettle/actions/workflows/ci.yml)
[![Licence: MIT OR Apache-2.0](https://img.shields.io/badge/licence-MIT%20OR%20Apache--2.0-blue.svg)](#licence)
[![Latest release](https://img.shields.io/github/v/release/darg-labs/ettle?include_prereleases&sort=semver)](https://github.com/darg-labs/ettle/releases)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/darg-labs/ettle/badge)](https://scorecard.dev/viewer/?uri=github.com/darg-labs/ettle)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

[Quickstart](#quickstart) · [Agent connectors](docs/agent-connectors.md) · [What doesn't work yet](#what-doesnt-work-yet) · [Roadmap](ROADMAP.md) · [Design](docs/design.md) · [Contributing](CONTRIBUTING.md) · [Discussions](https://github.com/orgs/darg-labs/discussions)

## At a glance

- **What it is:** the hub of a robotics programme. A programme is several
  projects (the cell or robot hardware, a learned skill, fleet operations) and
  the integration work that joins them. ettle keeps one typed, append-only
  record per project in the repository (requirements, interface-control records
  between subsystems, BOM parts, robots, firmware, calibrations, hazards, safety
  cases, sim/bench/field test runs, datasets, models and evidence) and checks
  go/no-go gates against it. A gate can look across projects: "the system field
  test needs every subsystem's bench gate to pass".
- **Where the facts come from:** wherever they already live. A coding agent
  reads Jira, Drive, Confluence, GitHub or Slack with the connectors it already
  has, maps what it read to ettle's schema following
  [the recipes](docs/agent-connectors.md), and proposes it as one batch that a
  person approves; every imported record keeps its source. Native read-only
  connectors (markdown, CSV, BOM, GitHub, and the JSON of
  [worldir](https://github.com/darg-labs/worldir),
  [graith](https://github.com/darg-labs/graith) and
  [haud](https://github.com/darg-labs/haud)) cover offline use and CI.
- **What it answers:** where each project is, what blocks it, and whether a gate
  passes. "Can we start the system field test?" gets every missing item, in every
  project it depends on, not a yes or no.
- **Who it is for:** small robotics teams and labs running more than one
  project at once, and the coding agents (Claude Code, Codex) working with them,
  through a JSON CLI, an MCP server and an Agent Skill.
- **Honest limits:** v0. Nothing is measured yet, so there is no CLAIMS file.
  Agents can only propose changes; a person approves each one. Gate templates
  are checklists for your own process, not certification. Projects of one
  programme must share a repository for gates to span them.

## Quickstart

```bash
git clone https://github.com/darg-labs/ettle && cd ettle
pip install -e .
ettle --root examples/robot-cell-programme gate check system-integration --to field
```

The example is a fictional programme: a screwdriving cell that assembles plate
brackets, built as three subsystem projects (the cell hardware, whose robot
requirements come from the product's CAD through worldir; an assembly skill
evaluated with graith; fleet operations, tracked in Jira) and one integration
project that owns the interfaces between them. Frozen on 1 March 2027. Can the
system field test start? Not yet, and ettle says why, across projects:

```
system-field-test (integration -> field): NOT YET  as of 2027-03-01
  Start the system field test
  [NO ] Every subsystem project passes its bench-exit gate
        2 of 3 projects do not meet gate bench-exit
        - fleet-ops: gate bench-exit does not pass (1 blocking)
            fleet-ops/no-blocked-issues: resolve issue:OPS-11 (Provision the site network VLAN for the cell controllers)
        - pick-skill: gate bench-exit does not pass (1 blocking)
            pick-skill/bench-evidence: requirement:SK-03 needs 1 test_run with stage=bench, result=pass, evidence present; has 0
  [ok ] Every interface between subsystems has an owner
  [NO ] Every interface between subsystems is verified
        2 of 3 interface do not meet status=verified
        - interface:IF-02: status is implemented, needs verified
        - interface:IF-03: status is agreed, needs verified
  [NO ] No high or critical hazard is open in any project of the programme
        1 hazard with severity in [high, critical], status=open must be resolved
        - resolve system-integration/hazard:HZ-02 (The console restarts a cell that an operator stopped at the cell)
  [ok ] The system safety case covering field operation is approved
```

`OPS-11` came from the team's Jira project through an agent's batch import;
its record shows which read it came from (`ettle --root examples/robot-cell-programme show fleet-ops issue:OPS-11`).
`ettle --root examples/robot-cell-programme status --all` rolls every project
up: phase, next gate, what blocks it, the interfaces and their status, and a
batch still waiting for a person (a decision taken in a chat thread).

The first example, [`examples/delivery-pilot`](examples/delivery-pilot), is a
single project: three pavement delivery robots, with a late part, an expired
calibration and a go decision that no longer holds
(`ettle --root examples/delivery-pilot gate check kerbside-pilot --to field`).
Add `--json` to any command for machine-readable output.

## Use it in your repository

```bash
ettle init                         # ettle.yaml, policy.yaml, an AGENTS.md section
ettle new arm-cell --template subsystem --role subsystem      # one project per subsystem
ettle new integration --template system-integration --role integration
# point each project.yaml at its docs folder, BOM, CSVs and tracker
ettle sync arm-cell                # read the sources; write only what changed
ettle status arm-cell              # phase, next gate, what needs attention
ettle status --all                 # every project, the interfaces, cross-project gates
ettle gate check integration --exit-code   # exit 7 if the next gate does not pass (for CI)
```

A project's sources are listed in its `project.yaml`:

```yaml
name: Bracket cell hardware
role: subsystem              # how the integration project's gates find it
phase: design                # where it started; go decisions move it on
gates: gates.yaml
sources:
  - {name: docs, type: docs, path: docs}              # markdown: front matter and tables
  - {name: bom, type: bom, path: bom.csv}             # Part No, Qty, Vendor, Lead time (weeks), ...
  - {name: calibrations, type: csv, kind: calibration, path: calibrations.csv}
  - {name: tracker, type: github, repo: your-org/your-robot, kind_labels: {hazard: hazard}}
  - {name: cad, type: worldir, path: worldir/*.json, priority: must, verification: [bench]}
  - {name: evals, type: graith, path: receipts/*.json, pass_if: {violation_pct: {lte: 0}}}
  - {name: shield, type: haud, path: shield-reports/, hazards: {"*": [HAZ-01, HAZ-02]}}
```

Facts that live in hosted tools (Jira, Drive, Confluence, Slack) come in through
your coding agent instead: see [With coding agents](#with-coding-agents).

People record facts that have no other home directly
(`ettle record arm-cell calibration CAL-7 --set robot=arm-1 --set type=imu ...`),
decide gates (`ettle gate decide arm-cell bench-start --decision go --by lead`,
refused while the gate fails) and waive what may be waived, with a reason and
an expiry (`ettle gate waive ...`).

## How it works

```
 Jira, Drive, Confluence,      agent maps to ettle kinds,
 GitHub, Slack (agent's    ──▶ propose_batch with the source ──▶ person approves ─┐
 own MCP connectors)                                                             │
                                                                                 ▼
 docs/ *.md, bom.csv, *.csv,  connectors     events.jsonl per project        fold, per project
 GitHub, worldir, graith, ──(read-only)──▶   (append-only, in git      ──▶  phase, attention,
 haud                                         or grite)                      gate results
            people: record, decide ──────────────▲                                │
                                                                                 ▼
                                    programme: gates that span projects, interfaces, status --all
```

- **One log.** Everything is an `Event`: `upsert` fields of an object, `retire`
  it, or `decide` a gate. State is a fold of the log in `(ts, id)` order, so
  every clone computes the same state however git merged the lines.
- **Typed objects.** Fifteen lifecycle kinds with pydantic schemas, exported to
  [`schema/`](schema) as JSON Schema. Extra fields and new kinds are allowed.
- **Interfaces.** An `interface` record says what passes between two subsystems
  (signals, messages, loads, power), who owns it and how far it has got
  (proposed, agreed, implemented, verified). References into another project are
  written `project/kind:id`, and `ettle doctor` checks them.
- **Gates across projects.** A `projects` check needs other projects' gates to
  pass (or to have a go that still holds), or a phase reached; any check can look
  at objects in other projects with `project:`. A cycle between projects is
  reported, not followed. The digest recorded with a decision covers what the
  gate saw in the other projects, so `gate verify` notices when that changes.
- **Gates in YAML.** Six checks (`exists`, `none`, `all`, `each`, `uniform`, `projects`)
  over small conditions, with dates relative to `$as_of`. Items can be
  advisory, and can be marked as never waivable. See the
  [design](docs/design.md#7-gates) and the shipped templates for a
  [mobile-robot pilot](src/ettle/templates/gates/mobile-robot-pilot.yaml), a
  [subsystem](src/ettle/templates/gates/subsystem.yaml) and
  [system integration](src/ettle/templates/gates/system-integration.yaml).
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
| `interface` | `a`, `b` (the subsystems), `type`, `exchanges`, `spec`, `status` (proposed, agreed, implemented, verified, ...), `verified_by` |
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
| `ettle new <slug> [--template T] [--role R]` | create a project from a gate template (`mobile-robot-pilot`, `subsystem`, `system-integration`) |
| `ettle projects` | list projects, phases and next gates |
| `ettle status --all [--write]` | the programme: every project, cross-project gates, interfaces; `--write` saves `state/programme.{json,md}` |
| `ettle import <project> --file F [--format records\|worldir\|graith\|haud] [--dry-run]` | queue records read elsewhere (or a worldir, graith or haud output) as one proposal |
| `ettle sync <project> [--source NAME] [--dry-run]` | run the connectors |
| `ettle status <project> [--as-of DATE] [--write]` | the snapshot; `--write` saves `state/snapshot.{json,md}` |
| `ettle gate list\|check\|decide\|waive\|verify ...` | gates |
| `ettle query <project> <kind> [--where f=v ...]` | find objects |
| `ettle show <project> <kind:id>` | one object, its history, where imported fields came from and what references it |
| `ettle log <project>` | recent events |
| `ettle record <project> <kind> <id> --set f=v ...` | record a fact (people) |
| `ettle proposals list\|show\|approve\|reject ...` | the agent proposal queue; `show` lists a batch's records and source (approve and reject need a terminal) |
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

ettle is meant to be called mid-task by an agent: "can we start the system
field test?" is one `gate_check` call that returns every missing item in every
project it depends on, and "where is the programme?" is one `programme_status`
call.

**Use the connectors the agent already has.** Coding agents already reach Jira,
Google Drive, Confluence, GitHub and Slack through MCP connectors; ettle does
not rebuild them. The agent reads with its own connector, maps what it read to
ettle's kinds without inventing fields, and calls `propose_batch` with the
records and a `source` block (connector, URL or id, when it was read). ettle
validates every record and queues them as one proposal that a person approves
or rejects as a unit; re-proposing unchanged data queues nothing; each record
keeps its source, shown by `show`, `log` and the audit log. Step-by-step
recipes (issues, documents, spreadsheets, chat threads) are in
[docs/agent-connectors.md](docs/agent-connectors.md) and in the Agent Skill.
Without MCP, `ettle import <project> --file records.jsonl` queues the same
proposal. worldir, graith and haud outputs go through `propose_import` or
`ettle import --format worldir|graith|haud`.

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

**MCP tools.** Read: `projects`, `programme_status`, `status`, `gate_check`,
`gates`, `query`, `show`, `log`, `schema`, `proposals`. Write, propose-only:
`propose_record`, `propose_batch`, `propose_import`, `propose_gate_decision`,
`propose_waiver`.

**Agents propose; people decide.** An agent's write becomes a proposal. A
person approves it with `ettle proposals approve <project> <id> --by <handle>`,
which needs an interactive terminal and a different name from the proposer, and
which refuses a "go" on a gate that does not pass. `policy.yaml` sets which
kinds agents may propose (not safety cases or waivers by default), whether they
may propose batches and how large, and has a kill switch. Every attempt, allowed or refused, goes into a hash-chained audit
log. There is no automatic approval tier.

## Related projects

- [worldir](https://github.com/darg-labs/worldir): compiles CAD into a typed
  engineering IR. Its robot-cell requirements (`worldir.cell.v1`) become draft
  requirements with the analysis as evidence, and its DFM findings
  (`worldir.dfm.v1`) a `dfm_report` a gate can require to have no blocking
  finding.
- [graith](https://github.com/darg-labs/graith): packages robot skills with
  their evaluation receipts. A `graith/0.1` receipt becomes a `test_run`, with a
  pass or fail from the criteria you give, plus the receipt as evidence.
- [haud](https://github.com/darg-labs/haud): a safety shield for robot
  policies. A `haud/report-0.1` run report becomes `shield_report` evidence:
  its rules, seeds and counts of interventions and violations, supporting the
  hazards you map its rules to (`hazards: {R1: HAZ-01, "*": HAZ-02}`; rules
  you do not map are listed, never guessed). A gate can then require it:

  ```yaml
  - id: shield-evidence
    say: Every mitigated high hazard has a shield report with no violations
    each:
      kind: hazard
      where: {severity: [high, critical], status: mitigated}
      has: {kind: evidence, via: supports, where: {type: shield_report, env_violations: 0, violations: 0}}
  ```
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
- No native GitLab, Jira-compatible export, Google Drive or test-rig (JUnit,
  ROS 2 bag) connectors yet. Hosted tools come in through an agent's own
  connectors and `propose_batch`; that path depends on the agent following the
  recipes, and ettle can only check that the records are valid, not that they
  match the source.
- Batch imports add and update records; they never retire one. An item deleted
  at the source has to be retired by a person.
- Gates span projects of one workspace (one repository). A programme split
  across repositories cannot be checked as one yet.
- Three gate templates (a small mobile-robot pilot, a subsystem, system
  integration). Templates shaped after industrial and service-robot safety
  standards are planned.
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

Licensed under either of

- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE) or
  <https://www.apache.org/licenses/LICENSE-2.0>)
- MIT license ([LICENSE-MIT](LICENSE-MIT) or <https://opensource.org/licenses/MIT>)

at your option. Copyright (c) 2026 the Darg Labs contributors.

The example programmes under [`examples/`](examples) and the test fixtures are
released under the same terms as the code.

Unless you explicitly state otherwise, any contribution intentionally submitted
for inclusion in the work by you, as defined in the Apache-2.0 license, shall be
dual licensed as above, without any additional terms or conditions.

<sub>A Darg Labs project · Scotland, UK · <a href="https://github.com/darg-labs">github.com/darg-labs</a></sub>
