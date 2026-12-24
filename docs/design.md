# ettle design

*ettle* (Scots, verb): to aim, to intend, to plan. Also, to try to do something.

This document records what ettle is for, the choices behind the first version,
and what is deliberately left out. The README is the short version.

## 1. The problem

A robotics programme is not a software project with extra steps, and it is
rarely one project. A robot cell, say, is the cell hardware, a learned skill
that runs on it and the operations that keep a fleet of cells running, each
with its own team, tracker and timeline, plus the integration work that joins
them. The system is only ready when every part is, and the parts meet at
interfaces that each team sees from one side only.

Before a robot leaves the workshop, a team has to know, and be able to show:

- which **requirements** the robot must meet, and how each one will be
  verified (analysis, inspection, simulation, bench, field);
- what is in the **bill of materials**, what has been ordered, what is late, and
  which part is on the critical path, because a ten-week lead time on a lidar
  decides the schedule more than any sprint plan;
- that each requirement was **tested in simulation, then on the bench, then in
  the field**, and where the evidence for each test lives;
- that the **hazard log** has no open high-severity items and that the **safety
  case** covering the next kind of operation has been approved;
- which **firmware** each robot runs and whether each robot's **calibrations**
  (IMU, camera intrinsics, lidar extrinsics) are current;
- which **dataset** and **model** versions a test used;
- who decided **go or no-go** at each gate, on what evidence, and whether that
  evidence still holds;
- across the programme: which **interfaces** between subsystems are agreed,
  implemented and verified, and whether every **subsystem** is ready before the
  system goes to the field.

Generic project tools model tasks, assignees and due dates. They have no idea
what a calibration is, so "are we ready for the system field test?" gets
answered in a meeting from memory and a spreadsheet. The facts exist, but they
are spread across Jira projects, shared drives, Confluence pages, chat threads,
BOM spreadsheets, CSV exports from test rigs and people's heads, and across
teams.

ettle is the **project and system-integration hub** of a robotics programme:
the one place where requirements, interfaces between subsystems, hazards,
calibrations, test evidence and release gates from every project meet. It is a
**typed, git-native record** per project (an append-only event log and a
schema for the lifecycle objects above), ways in from where the facts already
live, a computed snapshot of where each project and the whole programme is,
and **gate checks that pass or fail on recorded evidence**, can span projects,
and say exactly what is missing.

Facts come in two ways. A coding agent reads hosted tools with the connectors
it already has and proposes what it read as one batch, with the source, for a
person to approve; ettle does not rebuild those connectors. Native read-only
connectors read files in the repository, for offline use and CI.

It is built to be used by people and by coding agents (Claude Code, Codex and
others) in the same repository, through the same commands.

## 2. Principles

1. **The log is the truth; everything else is computed.** State, snapshots and
   gate results are derived from the event log and can be rebuilt at any time.
2. **Git-native.** The record lives in the repository, next to the code and the
   docs it describes. It branches, merges and is reviewed like code.
3. **Typed.** Every lifecycle kind has a schema, exported as JSON Schema. A typo
   in a status (`aproved`) is reported, rather than silently failing a gate.
4. **Read-only connectors.** ettle never writes to a team's tracker, drive or
   spreadsheet. It reads them.
5. **Explain every failure.** A gate check that says "no" without saying what
   is missing is no use. Each failing item lists the objects that are missing
   or in the way, and, for near misses, which condition each one failed.
6. **Nobody skips a gate quietly.** A "go" on a failing gate is refused. An
   exception is a *waiver*: named, reasoned, optionally expiring, recorded in
   the log, and impossible for items marked as not waivable.
7. **Agents propose, people decide.** Agents read freely and can queue
   proposals; they cannot change the record or approve anything.
8. **Use what is already there.** Agents already reach the team's tools; ettle
   takes what they read in its own schema, checks it and keeps its source,
   rather than shipping a client for every hosted service.
9. **Every fact keeps its source.** Imported records carry where they were read
   and when, so a reviewer can check them against the original.
10. **Small and boring.** Plain files, a few dependencies, no server, no
   database. CPU only.

## 3. Data model

### Events

One kind of thing is ever written: an `Event`.

| field | meaning |
|---|---|
| `id` | content-derived (`ev-` plus a SHA-256 prefix of the other fields) |
| `ts` | when it happened (source time if the source has one, otherwise when recorded), UTC |
| `project` | project slug |
| `op` | `upsert` (set fields), `retire` (hide the object), `decide` (a gate decision) |
| `kind`, `object_id` | which object; together they form a reference, `kind:id` |
| `data` | the fields being set; `null` removes a field |
| `source`, `source_key` | which connector type and which configured source wrote it, or `manual` / `proposal` |
| `locator` | where the fact came from: a file and line, a URL, or a proposal id |
| `actor` | a handle or role, when a person or an approved proposal wrote it |
| `provenance` | for imported facts: the connector, what was read (`uri`), the item (`record_uri`), when (`retrieved_at`), and the proposal that brought it in |

### Folding

The current state is a fold over the log:

- events apply in `(ts, id)` order, **never file order**, so two clones with
  the same events always compute the same state, whatever order a git merge
  left the lines in;
- `upsert` merges fields, last writer wins per field;
- `retire` hides an object; a later `upsert` brings it back;
- `decide` appends a gate decision; the project's phase is the starting phase
  moved on by each "go".

Per-field last-writer-wins is what lets several writers share one object: a
docs file can define a hazard and a person can later mark it mitigated, and a
re-sync of the unchanged docs file does not undo that.

### Lifecycle kinds

| kind | what it is | key fields |
|---|---|---|
| `requirement` | something the robot must do | `priority` (must/should/could/wont), `verification` (analysis, inspection, demo, sim, bench, field), `status` |
| `interface` | what passes between two subsystems | `a`, `b` (usually project slugs), `type` (mechanical, electrical, power, data, software, network, safety, process), `exchanges`, `spec`, `spec_sha256`, `version`, `status` (draft, proposed, agreed, implemented, verified, changed, superseded, retired), `requirements`, `verified_by` |
| `part` | one BOM line | `qty`, `supplier`, `lead_time_days`, `status` (not_ordered, quoted, ordered, shipped, received, cancelled), `eta`, `needed_by`, `critical` |
| `robot` | one physical unit | `serial`, `hw_revision`, `firmware` (component to version), `status` |
| `calibration` | one calibration of one sensor on one robot | `robot`, `type`, `performed_on`, `valid_until`, `result` |
| `firmware_release` | a firmware build robots may run | `component`, `version`, `sha256`, `status` |
| `hazard` | a hazard log entry | `severity`, `likelihood`, `mitigation`, `status`, `mitigated_by` |
| `safety_case` | the argument that operation in a scope is safe enough | `scope`, `status` (draft, in_review, approved, ...), `hazards`, `evidence` |
| `test_run` | one sim, bench or field test | `stage`, `requirements`, `robot`, `result`, `evidence`, `dataset`, `model`, `firmware` |
| `dataset`, `model` | versioned data and learned models | `version`, `uri`, `sha256`, `licence` / `datasets`, `metrics` |
| `evidence` | a report, log, video, review or shield report | `type`, `uri`, `sha256`, `supports` |
| `issue`, `document` | tracker items and docs, as ingested | `state`, `labels`, `blocked` / `path`, `sha256` |
| `waiver` | an exception to one gate item (id `gate/item`) | `reason`, `by`, `expires_on`, `status` |

Every kind accepts extra fields, and unknown kinds are kept as generic
objects, so a team can record more than ettle knows about without a code
change. References between objects are `kind:id` strings, or bare ids in fields
whose target kind is known (a calibration's `robot: kp-03`). A reference into
another project of the same workspace is written `project/kind:id`
(`cell-hardware/test_run:BEN-C03`). `ettle doctor` reports references that
point nowhere, in either form.

### Projects and the programme

A workspace holds every project of a programme, one folder each. A project's
`project.yaml` may give its `role` (for example `subsystem` or `integration`)
and `depends_on`. Interface records usually live in the integration project,
with `a` and `b` naming the subsystem projects. Each project keeps its own log
and folds on its own; nothing is shared but the workspace. `ettle status --all`
(`programme_status` over MCP) rolls the projects up: phase, next gate and what
blocks it, a merged attention list by severity, open proposals, critical-path
parts, stale decisions, the interfaces and their status, and which gates
depend on which projects. `ettle doctor` reports dependency cycles and
`depends_on` entries that are not projects.

## 4. Storage

ettle keeps three append-only streams per project: `events`, `proposals` and
`audit`. Two backends implement the same small interface (`read`, `append`).

**`jsonl` (default).** One JSON Lines file per stream in the project folder.
Each record is written as one line, under an exclusive lock, and flushed to
disk; a torn last line (power loss mid-write) is skipped on read and reported
by `ettle doctor`. `ettle init` marks `projects/**/*.jsonl` with git's `union`
merge driver, so two branches that both appended records merge without a
conflict, and because folding sorts by `(ts, id)` the merged order does not
matter. Reviewers see the change to the record as a diff in the pull request.

**`grite`.** The record lives in [grite](https://github.com/tokenshore/grite)'s
write-ahead log under `refs/grite/*`, following the label conventions other
grite-based tools use:

- one grite issue per lifecycle object (or proposal, or audit log), labelled
  `ettle:project:<slug>`, `ettle:stream:<stream>` and `ettle:key:<digest>`,
  titled with the readable key, so `grite issue list --label ettle:stream:events`
  lists a project's objects;
- one grite comment per ettle record, holding the record as JSON in an
  `ettle-record` fenced block;
- retiring an object closes its grite issue; reviving it reopens the issue.

ettle drives grite only through its CLI (`--json --no-daemon`) and reads
everything with one `grite export`. In exchange, the grite backend gets grite's
crash-safe appends, CRDT merge on `grite sync`, per-actor identities and
optional signing, and the working tree stays clean. That suits teams with many
agents writing at once (the pattern brat uses for parallel coding agents). The
jsonl backend suits teams who want the record visible in code review. A
workspace picks one in `ettle.yaml`.

The fold does not care which backend the events came from: the same log gives
the same state, and the test suite checks both.

## 5. Connectors

A connector reads one source and returns records. The contract:

- **read-only**: a connector never writes to its source;
- `fetch()` does the I/O and returns raw payloads, and `normalize()` is pure,
  so it can be re-run over saved raw data;
- object ids come from the source (part numbers, issue numbers, hazard ids),
  never from randomness;
- a fetch is either **complete** (everything the source holds; objects that
  disappear are retired, but only objects that source created) or
  **incremental** (a watermark; nothing is retired).

`ettle sync` compares each record with what the same source contributed last
time and writes only the difference, so re-syncing unchanged sources writes
nothing.

Shipped in v0:

| type | reads | notes |
|---|---|---|
| `worldir` | worldir JSON files | `worldir.cell.v1`: one draft `requirement` per stated value (reach, repeatability, degrees of freedom, drivers, payload when stated), the analysis as `evidence` with worldir's abstentions kept; `worldir.dfm.v1`: one `dfm_report` evidence with counts and findings. Ids are stable per source file |
| `graith` | graith receipts, or a bundle folder | a `graith/0.1` receipt becomes a `test_run` (stage `sim`) and the receipt as `evidence`; `pass_if` conditions on metric means give pass or fail (without them, `inconclusive`). A bundle folder with `graith.toml` adds a `model` for the skill |
| `docs` | a markdown folder | every file becomes a `document`; front matter can declare one object, a list of objects, or a table in the body (`table: hazard`), which suits hazard logs and requirement lists; `kind:id` references in the text become links |
| `csv` | any CSV, one object per row | header normalisation, dotted headers nest (`firmware.main`), list cells split on `;` |
| `bom` | a BOM CSV | knows common header spellings (Part No, MPN, Vendor, Lead time (weeks), Need by, ...) and status words (PO placed, in transit, delivered) |
| `github` | issues and pull requests | through `gh api` (GET only), incremental by `updated_at`; `blocked` label; issues with a mapped label (for example `hazard`) also become lifecycle objects, with `key:value` labels as fields |

Next, tracked on the roadmap: GitLab issues, a Jira-compatible CSV or JSON
export, test-rig result formats (JUnit XML, ROS 2 bag metadata), and a
semantic docs connector.

### Imports through the agent's connectors

Hosted tools (Jira, Google Drive, Confluence, GitHub, Slack and the like) are
read by the coding agent, with the MCP connectors it already has. The agent
maps what it read to ettle's kinds, following the recipes in
[agent-connectors.md](agent-connectors.md), and calls `propose_batch` with the
records and a `source` block: the connector, what was read (a URL, a query or
an id) and when. `ettle import <project> --file records.jsonl` does the same
from a file. Then:

- every record is checked against its kind's schema, merged with what the
  record already holds; one invalid record refuses the batch, and the refusal
  lists every problem at once;
- policy decides whether agents may propose batches, which kinds, and how many
  records at most;
- each record is compared with what this connector contributed before and
  with the current value; fields that match are dropped, and a record with
  nothing left is dropped, so re-proposing unchanged data queues nothing (the
  same rule as `ettle sync`), and a person's later correction is not undone by
  an unchanged re-read;
- what remains is one proposal, approved or rejected as a unit; its id is
  derived from its content without the retrieval time, so reading the same data
  twice while it waits gives the same proposal;
- approval writes one event per record, with `source: import`,
  `source_key: import:<connector>`, the item's link as `locator`, and a
  `provenance` block; `show` lists an object's provenance, `log` prints it, and
  the audit records carry the source of every batch proposed and approved.

Batches never retire objects. ettle can check that imported records are valid,
not that they match the source; that is the reviewer's job, and why each record
links back to it. worldir and graith outputs need no mapping: `propose_import`
and `ettle import --format worldir|graith` run the importers above and propose
the result as a batch.

## 6. The snapshot

`ettle status` computes, for a given `as_of` date:

- the **phase** (starting phase plus each go decision) and the result of the
  next gate(s), with every missing item;
- an **attention list**, ordered by severity: open high or critical hazards,
  parts that will arrive after they are needed (projected from `eta`, or from
  `lead_time_days` if not yet ordered), blocked issues, failed or expired
  calibrations, failing latest tests per requirement and stage, firmware drift
  across the fleet, and **go decisions that no longer hold** because their gate
  would now fail;
- procurement (open parts, late parts, the longest wait), the fleet table
  (firmware and the latest calibration of each type per robot), test counts by
  stage, counts by kind, data problems, and when each source last wrote.

The snapshot is deterministic for a given log and date. `--write` saves it as
`state/snapshot.json` and `state/snapshot.md`, so its history shows up in git.
A project can freeze `as_of` in `project.yaml`; the example does, so its output
never drifts.

## 7. Gates

A project's `gates.yaml` lists its phases and the gates between them. Each gate
has items, and each item has exactly one check:

| check | passes when |
|---|---|
| `projects` | other projects of the workspace meet a condition: a gate of theirs passes now (`need: passes`, the default), or has a go decision that still holds (`need: go`), or they are in one of the listed phases (`phase:`). `select` is a slug, a list, `"*"` or `{role: subsystem}` |
| `exists` | at least `min` objects of a kind match a condition |
| `none` | no object matches (for example, open high hazards) |
| `all` | every selected object also meets `require`; `min` stops an empty set passing |
| `each` | every selected object has at least `has.min` linked objects (`has.via` points at it) that match `has.where`, for example "every robot has an in-date IMU calibration" |
| `uniform` | every selected object has the same value of a field (one firmware) |

Any object check can look across projects with `project:` (a slug, a list,
`"*"` or `{role: ...}`); the objects of those projects are checked together and
named `project/kind:id` in explanations. `each` links children to parents only
within one project. A gate that looks at other projects folds them when it is
checked; a cycle (A's gate needs B's, which needs A's) is reported as a failing
item, never followed.

Conditions are small and closed: equality, one-of, comparison (dates and
numbers), contains, present/empty, set/unset, on dotted field paths, with
`$as_of`, `$as_of-90d` and `$as_of+14d` for dates. There is no expression
language to learn or to escape from.

Items are `required` or `advisory` (advisory failures never block), and
`waivable` or not. Waivers are lifecycle objects (`waiver:gate/item`), so they
are in the log with who, why and until when, and they surface in every gate
result.

Example (the field-test gate from the shipped template):

```yaml
- id: field-test
  from: bench
  to: field
  requires:
    - id: safety-case-approved
      say: The safety case covering field operation is approved
      waivable: false
      exists: {kind: safety_case, where: {status: approved}}
    - id: no-open-high-hazards
      say: No high or critical hazard is still open
      waivable: false
      none: {kind: hazard, where: {severity: [high, critical], status: open}}
    - id: imu-calibrated
      say: Every robot has an in-date, passing IMU calibration
      waivable: false
      each:
        kind: robot
        where: {status: {ne: retired}}
        min: 1
        has: {kind: calibration, via: robot, where: {type: imu, result: pass, valid_until: {gte: $as_of}}}
    - id: sim-evidence
      say: Every must-have requirement verified in sim has a passing sim test with evidence
      each:
        kind: requirement
        where: {priority: must, verification: {contains: sim}}
        has: {kind: test_run, via: requirements, where: {stage: sim, result: pass, evidence: {nonempty: true}}}
```

And what `ettle gate check kerbside-pilot field-test` says about the example
project (abridged):

```
field-test (bench -> field): NOT YET  as of 2027-03-01
  [NO ] Every robot has an in-date, passing IMU calibration
        - robot:kp-03 needs 1 calibration with type=imu, result=pass, valid_until >= 2027-03-01; has 0
            calibration:CAL-105: valid_until is 2027-02-14, needs on or after 2027-03-01
  [NO ] Every must-have requirement verified in sim has a passing sim test with evidence
        - requirement:REQ-07 needs 1 test_run with stage=sim, result=pass, evidence present; has 0
            test_run:SIM-020: evidence is empty
```

A cross-project gate, from the shipped `system-integration` template:

```yaml
- id: system-field-test
  from: integration
  to: field
  requires:
    - id: subsystems-released
      say: Every subsystem project passes its bench-exit gate
      waivable: false
      projects: {select: {role: subsystem}, gate: bench-exit}
    - id: interfaces-verified
      say: Every interface between subsystems is verified
      all: {kind: interface, where: {status: {ne: retired}}, require: {status: verified}, min: 1}
    - id: no-open-high-hazards
      say: No high or critical hazard is open in any project of the programme
      waivable: false
      none: {kind: hazard, project: "*", where: {severity: [high, critical], status: open}}
```

A subsystem that keeps its own interface records can require them too:
`all: {kind: interface, require: {status: verified}, min: 1}`.

What it says about the example programme (abridged):

```
system-field-test (integration -> field): NOT YET  as of 2027-03-01
  [NO ] Every subsystem project passes its bench-exit gate
        2 of 3 projects do not meet gate bench-exit
        - fleet-ops: gate bench-exit does not pass (1 blocking)
            fleet-ops/no-blocked-issues: resolve issue:OPS-11 (Provision the site network VLAN for the cell controllers)
        - pick-skill: gate bench-exit does not pass (1 blocking)
            pick-skill/bench-evidence: requirement:SK-03 needs 1 test_run with stage=bench, result=pass, evidence present; has 0
  [NO ] Every interface between subsystems is verified
        2 of 3 interface do not meet status=verified
        - interface:IF-02: status is implemented, needs verified
        - interface:IF-03: status is agreed, needs verified
```

**Decisions.** `ettle gate decide` records a go or no-go as a `decide` event
that carries the check result and a digest of every object the gate consulted
(for a gate that looks at other projects, also what it saw there: their gate
results and digests, or their objects, so a change upstream shows up in
`gate verify`).
A go is refused while the gate fails, and refused if the project is not in the
gate's starting phase. `ettle gate verify` re-checks the latest decision: the
evidence may have *changed* (normal as work goes on), and the decision is
*stale* if it was a go and the gate would no longer pass. Stale decisions go to
the top of the attention list.

The shipped templates (`mobile-robot-pilot`, `subsystem`,
`system-integration`) are starting points written for ettle, not copies of any
standard. Templates inspired by the structure of
industrial and service-robot safety standards, written in our own words, are on
the roadmap.

## 8. Agents

ettle is meant to be driven by coding agents as much as by people, so every
surface has an agent-friendly form.

**CLI.** Every command takes `--json` and prints one envelope,
`{"schema_version": 1, "ok": true, "data": ...}` or
`{"ok": false, "error": {"code", "message", "details"}}`, with sorted keys. The
error codes and exit codes follow grite's contract (0 ok, 2 invalid arguments,
3 not found, 4 conflict or policy refusal, 5 environment, 1 other), plus 7 for
`gate check --exit-code` when a gate does not pass, so CI can block a merge on
a gate.

**MCP server** (`ettle mcp`, stdio, newline-delimited JSON-RPC, no extra
dependencies). Read tools, always on:

| tool | answers |
|---|---|
| `projects` | which projects, which phase, which gates next |
| `status` | where a project is and what needs attention |
| `gate_check` | does a gate pass, and what is missing; `to_phase: field` answers "can we start field testing?" |
| `gates` | phases and gate definitions |
| `query` | objects of a kind matching conditions (row limit 500) |
| `show` | one object, its event history, and what references it |
| `log` | recent events |
| `schema` | JSON Schema of a kind |
| `proposals` | the proposal queue |
| `programme_status` | every project at once: phases, blockers, interfaces, cross-project gates |

Write tools, propose-only, hidden with `--read-only` or when policy switches
them off: `propose_record`, `propose_batch` (records read with the agent's own
connectors, with their source), `propose_import` (a worldir or graith output),
`propose_gate_decision`, `propose_waiver`.
Read tools carry `readOnlyHint`; propose tools carry `idempotentHint`.

**The policy layer** sits between an agent's write tool and the record, in the
pattern of [mpl](https://github.com/tokenshore/mpl) (typed contracts, policy
decisions, provable audit) and [ormai](https://github.com/neul-labs/ormai)
(scoped, capped agent access):

1. *Contract*: arguments must match the tool's schema (no unknown keys, right
   types), and the proposed object must still validate against its kind's
   schema once merged with its current fields.
2. *Policy*: `policy.yaml` holds a kill switch, a project allowlist, the kinds
   agents may propose (by default test runs, evidence, calibrations, hazards,
   requirements, interfaces, issues, documents, parts, datasets and models, but
   not safety cases or waivers), whether gate decisions, waivers and batches may
   be proposed, a cap on open proposals and one on records per batch.
3. *Queue*: an allowed call becomes a proposal with a content-derived id, so a
   retried call does not queue the same change twice.
4. *Human approval*: `ettle proposals show` lists what a proposal holds (for a
   batch, every record and its source); `ettle proposals approve <project> <id> --by <handle>`.
   The approver must be named and must not be the proposer; approval needs an
   interactive terminal unless `ETTLE_APPROVE_NONINTERACTIVE=1` is set by a
   person's own script; a proposed go is re-checked at approval and refused if
   the gate fails, and a batch is checked again against the record as it is
   then. **There is no automatic tier.** We may add one later for
   narrow, reversible kinds (linking evidence to a test run), but only with
   evidence that it is safe.
5. *Audit*: every agent write attempt, allowed or denied, and every approval or
   rejection is appended to a hash-chained audit stream (each record carries
   the hash of the chain head before it). `ettle audit verify` checks every
   hash; branches created by a git merge are reported, not treated as damage.

**Threat model, honestly.** The policy layer stops an agent that uses ettle's
tools from changing the record. It does not stop an agent with unrestricted
shell access from editing `events.jsonl` or setting the approval variable. For
that, use the host's permission system: the Claude Code plugin README gives
`deny` rules for the approval commands, and Codex's sandbox has no terminal.
With the grite backend, signed grite actors make agent writes attributable.

**Packaging for hosts.**

- *Agent Skill*: `SKILL.md` (shipped in the package, installed by
  `ettle install-skill`, and in the plugin) tells an agent when to use ettle,
  to check rather than guess, never to approve, and how to map what it reads
  with its own connectors (the recipes, in short).
- *Claude Code plugin*: `integrations/claude-code/` with
  `.claude-plugin/plugin.json`, `.mcp.json` (runs `ettle mcp`) and the skill; a
  marketplace manifest at the repository root. CI runs `claude plugin validate`.
- *Codex*: `integrations/codex/` with the `config.toml` entry and an
  `AGENTS.md` snippet. `ettle init` writes the snippet into the repository's
  `AGENTS.md` between markers and keeps it current, as `grite init` does.
- *Homebrew*: a formula draft in `packaging/homebrew/`, not published.

## 9. Why Python

ettle is Python (3.10 or newer) with two runtime dependencies, pydantic and
PyYAML.

- pydantic gives validation and JSON Schema export from the same class, which
  is exactly the schema story ettle needs.
- Robotics teams already live in Python: ROS 2 tooling, data pipelines, test
  rigs. Writing a connector for an in-house CSV or rig format should not need a
  Rust toolchain.
- The scale is small: a project has thousands of events, not millions, and the
  work is I/O, YAML and CSV, not computation.
- Distribution is `pip install` (or `uvx`); the MCP server is part of the
  same command, so `claude mcp add ettle -- ettle mcp` just works.

grite, which ettle can use as a store, is a Rust binary that ettle calls
through its CLI, so ettle gets grite's speed where it matters without a build
dependency.

## 10. Related tools

ettle sits in a family of agent-facing tools and borrows from them:

| tool | how ettle uses it |
|---|---|
| [grite](https://github.com/tokenshore/grite) | optional store backend; gate gaps become grite work items (`ettle work sync`); CLI JSON contract and `AGENTS.md` handling follow grite's |
| [brat](https://github.com/tokenshore/brat) | the label mapping for objects-as-grite-issues follows brat's; brat's convoys could pick up ettle's gap items |
| [mpl](https://github.com/tokenshore/mpl) | the pattern for contracts, policy decisions and the audit trail of agent writes; ettle's MCP server could sit behind an mpl proxy (not yet tried) |
| [ormai](https://github.com/neul-labs/ormai) | the pattern for safe agent data access: typed read tools, scoped projects, row limits |
| [stratafs](https://github.com/neul-labs/stratafs) | candidate for a semantic docs connector (search a large docs tree for evidence) |
| [memorg](https://github.com/neul-labs/memorg) | candidate for agent memory across sessions; not used in v0 |
| [agentvfs](https://github.com/tokenshore/agentvfs), [ringlet](https://github.com/tokenshore/ringlet), [stkd](https://github.com/tokenshore/stkd) | not used; agentvfs checkpoints would suit "try this sync and roll back" |

And with other Darg Labs projects:

- [worldir](https://github.com/darg-labs/worldir), the CAD-to-engineering-IR
  compiler: its robot-cell requirements and DFM findings come in through the
  `worldir` importer (above), so a cell subsystem's requirements trace back to
  the product's CAD.
- [graith](https://github.com/darg-labs/graith), packages for robot skills: its
  evaluation receipts become sim test runs through the `graith` importer, and a
  bundle becomes a `model`, so a gate can require "the skill's sealed
  evaluation passes its criteria".
- [haud](https://github.com/darg-labs/haud), the safety shield: its
  `haud/report-0.1` run reports come in through the `haud` importer as
  `evidence` of type `shield_report`, carrying the rules checked and the counts
  of interventions, blocks, traps and violations. The hazards a report
  supports come from a rule-to-hazard map the team gives (`hazards`), since
  only the hazard log knows which rule mitigates what; unmapped rules are
  listed, not guessed. A safety case can cite the evidence and a gate can
  require it, for example "every mitigated high hazard has a shield report
  with `env_violations: 0`" (`each` over hazards, `has` evidence `via:
  supports`). graith receipts of shielded skills carry intervention counts
  too, as test runs.
- [waremax](https://github.com/darg-labs/waremax), the warehouse simulator:
  its seeded runs can be `test_run`s at stage `sim` for fleet projects.
- [rus](https://github.com/darg-labs/rus), the robotics runtime: its
  shield-checked plan traces are bench and field evidence.

## 11. Non-goals for v0

- No web UI, no server, no database. `state/snapshot.md` and the CLI are the
  views; a static web view is on the roadmap.
- No outward writes: ettle never comments on an issue or edits a document.
  If notifications arrive, they will go through the same proposal and approval
  path.
- No scheduling or resource planning. ettle says what blocks a gate, not who
  should do it by when.
- No certification claims. A gate template inspired by a safety standard is a
  checklist for a team's own process, not compliance.

## 12. Known gaps

These are tracked as issues and listed in the README's "What doesn't work yet".

- The GitHub connector is tested against fixtures and a mocked `gh`, not yet
  against a live repository in CI.
- No native GitLab, Jira-compatible export or Google Drive connectors yet;
  those tools come in through an agent's connectors and `propose_batch`, which
  depends on the agent following the recipes.
- Batch imports never retire objects.
- Gates span the projects of one workspace; a programme split across
  repositories cannot be checked as one.
- `ettle sync` on the grite backend starts one grite process per record, so a
  first sync of a large project is slow; batching is on the roadmap.
- Concurrent writers on the jsonl backend are safe on POSIX (file locks); on
  Windows there is no lock.
- Approval needs a terminal; there is no web or chat approval flow.
- Waiver and decision events record a handle, not a verified identity, unless
  the grite backend is used with signing.
