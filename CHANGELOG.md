# Changelog

All notable changes to ettle are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). Before 1.0, a minor
version may change the event format or the CLI.

## [Unreleased]

### Added

- haud importer: a `haud/report-0.1` run report becomes `shield_report`
  evidence (rules checked, seeds, interventions, blocks, traps and both
  violation counts), supporting the hazards given in a rule-to-hazard map
  (`hazards`), with unmapped rules listed. Available as `ettle import --format
  haud`, the `propose_import` MCP tool and a `haud` source type, with a
  documented gate item that requires a clean shield report for every mitigated
  high hazard (#8).

## [0.1.0] - 2026-12-22

The initial public release. ettle is the project and system-integration record
of a robotics programme: requirements, interfaces between subsystems, BOM,
robots, calibrations, hazards, safety cases, test runs, datasets, models and
evidence pulled from the places a team already keeps them, kept as one typed,
append-only record per project in the git repository, and checked against
go/no-go gates, which can span projects, by people or by their coding agents.

### Added

- **Event model and stores.** Every change is an `Event` (`upsert`, `retire`
  or `decide`); state is a fold of the log in `(ts, id)` order, so every clone
  computes the same state. Fifteen typed lifecycle kinds with pydantic
  schemas, exported as JSON Schema in [`schema/`](schema), among them
  `interface` records for what passes between subsystems
  ([#33](https://github.com/darg-labs/ettle/issues/33)). Two stores: JSON
  Lines files in the project folder (merged with git's union driver) and
  [grite](https://github.com/tokenshore/grite)'s write-ahead log in
  `refs/grite/*`.
- **Read-only connectors.** A docs folder (Markdown front matter and tables),
  CSV files, a BOM CSV and GitHub issues. `ettle sync` writes only what
  changed and never writes back to a source; a re-sync is a no-op.
- **worldir and graith importers** and connectors: worldir cell requirements
  and DFM findings become requirements and evidence, graith evaluation
  receipts and bundles become sim test runs, models and evidence
  ([#29](https://github.com/darg-labs/ettle/issues/29),
  [#30](https://github.com/darg-labs/ettle/issues/30)).
- **Batch imports** of what a coding agent reads with its own connectors
  (Jira, Drive, Confluence, GitHub, Slack): the `propose_batch` MCP tool and
  `ettle import <project> --file`. A batch is checked as a whole, keeps only
  what changed, is approved as one proposal, and every record keeps its source
  (`provenance`, shown by `show`, `log`, `proposals show` and the audit log).
  Recipes in [`docs/agent-connectors.md`](docs/agent-connectors.md) and the
  Agent Skill.
- **Gates in YAML.** Five object checks (`exists`, `none`, `all`, `each`,
  `uniform`) with dates relative to `$as_of`, advisory and never-waivable
  items, and three templates: a mobile-robot pilot, `subsystem` and
  `system-integration`. `ettle gate check` explains every missing item and
  exits 7 for CI when a gate does not pass. Go decisions are refused while a
  gate fails; waivers carry a reason and an expiry.
- **Gates that span projects.** The `projects` check, a `project:` scope on
  any object check, and cross-project references `project/kind:id`; a
  decision records a digest of what it saw in other projects
  ([#34](https://github.com/darg-labs/ettle/issues/34)).
- **Snapshot.** `ettle status` gives phase, next gate and what needs
  attention (open high hazards, late parts, blocked issues, expired
  calibrations, failing tests, firmware drift, procurement critical path).
- **Programme roll-up.** `ettle status --all` and the `programme_status` MCP
  tool show every project of a programme at once: phases, blockers,
  interfaces and cross-project gates
  ([#36](https://github.com/darg-labs/ettle/issues/36)). Projects can state a
  `role` and `depends_on`; `ettle doctor` reports dependency cycles.
- **Work items.** `ettle work sync` files each missing gate item as a grite
  issue and closes it when the item passes.
- **CLI.** `init`, `new`, `projects`, `sync`, `import`, `status` (with
  `--all`), `gate`, `query`, `show`, `log`, `record`, `proposals`,
  `audit verify`, `doctor`, `work sync`, `schema`, `install-skill` and `mcp`,
  each with `--json` output in a versioned envelope and stable error and exit
  codes.
- **For coding agents.** An MCP server on stdio with ten read tools (among
  them `programme_status`) and five propose-only write tools
  (`propose_record`, `propose_batch`, `propose_import`,
  `propose_gate_decision`, `propose_waiver`); an Agent Skill; a Claude Code
  plugin and marketplace entry; a Codex `AGENTS.md` snippet.
- **Agents propose, people decide.** Agent writes become proposals that a
  person approves in an interactive terminal under a different name; a
  `policy.yaml` limits what agents may propose, whether they may propose
  batches and how large, and has a kill switch; every attempt goes into a
  hash-chained audit log.
- **Worked examples.**
  [`examples/robot-cell-programme`](examples/robot-cell-programme), a
  fictional screwdriving-cell programme of three subsystem projects and one
  integration project, whose system field-test gate fails across projects
  with explanations; and [`examples/delivery-pilot`](examples/delivery-pilot),
  a fictional pavement-delivery pilot whose field-test gate fails with
  explanations.
- CI on Python 3.10 and 3.13 with the grite backend; the example gates, the
  programme example's cross-project gate, re-sync and re-import checks; and
  Claude Code plugin validation.
- README, [design document](docs/design.md), [roadmap](ROADMAP.md) in which
  every line is an issue, contributing guide, security policy and code of
  conduct.

### Security

- OpenSSF Scorecard workflow, Dependabot for GitHub Actions and pip, and
  GitHub Actions pinned to full commit SHAs.

### Known limitations

- Nothing is measured yet, so there is no CLAIMS file
  ([#12](https://github.com/darg-labs/ettle/issues/12)).
- The GitHub connector is tested against saved responses and a mocked `gh`,
  not a live repository ([#3](https://github.com/darg-labs/ettle/issues/3)).
- No native GitLab, Jira-compatible export, shared-drive or test-rig
  connectors yet
  ([#1](https://github.com/darg-labs/ettle/issues/1),
  [#5](https://github.com/darg-labs/ettle/issues/5),
  [#6](https://github.com/darg-labs/ettle/issues/6),
  [#7](https://github.com/darg-labs/ettle/issues/7)). Hosted tools come in
  through an agent's own connectors and `propose_batch`; ettle checks that
  the records are valid, not that they match the source.
- Batch imports add and update records; they never retire one.
- Gates span projects of one workspace (one repository) only.
- Three gate templates; gate templates are checklists for your own process,
  not certification.
- The grite backend starts one grite process per record, so a first sync of a
  large project is slow ([#11](https://github.com/darg-labs/ettle/issues/11)).
- Approval is CLI-only. On Windows the jsonl store has no file lock
  ([#4](https://github.com/darg-labs/ettle/issues/4)).
- Not on PyPI or Homebrew yet; the Homebrew formula is a draft.

[Unreleased]: https://github.com/darg-labs/ettle/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/darg-labs/ettle/releases/tag/v0.1.0
