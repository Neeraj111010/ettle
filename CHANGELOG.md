# Changelog

All notable changes to ettle are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). Before 1.0, a minor
version may change the event format or the CLI.

## [Unreleased]

### Added

- OpenSSF Scorecard workflow, Dependabot for GitHub Actions and pip, and
  GitHub Actions pinned to full commit SHAs.
- Batch imports of what a coding agent reads with its own connectors: the
  `propose_batch` MCP tool and `ettle import <project> --file`. A batch is
  checked as a whole, keeps only what changed, is approved as one proposal, and
  every record keeps its source (`provenance`, shown by `show`, `log`,
  `proposals show` and the audit log). Recipes in `docs/agent-connectors.md`
  and the Agent Skill.
- `interface` records for what passes between subsystems (#33).
- Gates that span projects: the `projects` check and a `project:` scope on any
  object check; cross-project references `project/kind:id` (#34).
- `ettle status --all` and the `programme_status` MCP tool: every project of a
  programme at once (#36). Projects can state a `role` and `depends_on`;
  `ettle doctor` reports dependency cycles.
- worldir and graith importers and connectors, and the `propose_import` MCP
  tool (#29, #30).
- `subsystem` and `system-integration` gate templates, and the
  `robot-cell-programme` example.

## [0.1.0] - 2026-12-22

The initial public release. ettle is the integration point for a robotics
project's state: requirements, BOM, robots, calibrations, hazards, safety
cases, test runs, datasets, models and evidence pulled from the places a team
already keeps them, kept as one typed, append-only record in the git
repository, and checked against go/no-go gates by people or by their coding
agents.

### Added

- **Event model and stores.** Every change is an `Event` (`upsert`, `retire`
  or `decide`); state is a fold of the log in `(ts, id)` order, so every clone
  computes the same state. Fourteen typed lifecycle kinds with pydantic
  schemas, exported as JSON Schema in [`schema/`](schema). Two stores: JSON
  Lines files in the project folder (merged with git's union driver) and
  [grite](https://github.com/tokenshore/grite)'s write-ahead log in
  `refs/grite/*`.
- **Read-only connectors.** A docs folder (Markdown front matter and tables),
  CSV files, a BOM CSV and GitHub issues. `ettle sync` writes only what
  changed and never writes back to a source; a re-sync is a no-op.
- **Gates in YAML.** Five checks (`exists`, `none`, `all`, `each`, `uniform`)
  with dates relative to `$as_of`, advisory and never-waivable items, and a
  mobile-robot pilot template. `ettle gate check` explains every missing item
  and exits 7 for CI when a gate does not pass. Go decisions are refused while
  a gate fails; waivers carry a reason and an expiry.
- **Snapshot.** `ettle status` gives phase, next gate and what needs
  attention (open high hazards, late parts, blocked issues, expired
  calibrations, failing tests, firmware drift, procurement critical path).
- **Work items.** `ettle work sync` files each missing gate item as a grite
  issue and closes it when the item passes.
- **CLI.** `init`, `new`, `projects`, `sync`, `status`, `gate`, `query`,
  `show`, `log`, `record`, `proposals`, `audit verify`, `doctor`, `work sync`,
  `schema`, `install-skill` and `mcp`, each with `--json` output in a
  versioned envelope and stable error and exit codes.
- **For coding agents.** An MCP server on stdio with nine read tools and three
  propose-only write tools (`propose_record`, `propose_gate_decision`,
  `propose_waiver`); an Agent Skill; a Claude Code plugin and marketplace
  entry; a Codex `AGENTS.md` snippet.
- **Agents propose, people decide.** Agent writes become proposals that a
  person approves in an interactive terminal under a different name; a
  `policy.yaml` limits what agents may propose and has a kill switch; every
  attempt goes into a hash-chained audit log.
- **Worked example.** [`examples/delivery-pilot`](examples/delivery-pilot), a
  fictional pavement-delivery pilot whose field-test gate fails with
  explanations.
- CI on Python 3.10 and 3.13 with the grite backend, the example gate and
  re-sync checks, and Claude Code plugin validation.
- README, [design document](docs/design.md), [roadmap](ROADMAP.md) linked to
  issues #1-#16, contributing guide, security policy and code of conduct.

### Known limitations

- Nothing is measured yet, so there is no CLAIMS file
  ([#12](https://github.com/darg-labs/ettle/issues/12)).
- The GitHub connector is tested against saved responses and a mocked `gh`,
  not a live repository ([#3](https://github.com/darg-labs/ettle/issues/3)).
- No GitLab, Jira-compatible export, shared-drive or test-rig connectors yet
  ([#1](https://github.com/darg-labs/ettle/issues/1),
  [#5](https://github.com/darg-labs/ettle/issues/5),
  [#6](https://github.com/darg-labs/ettle/issues/6),
  [#7](https://github.com/darg-labs/ettle/issues/7)).
- One gate template; gate templates are checklists for your own process, not
  certification.
- The grite backend starts one grite process per record, so a first sync of a
  large project is slow ([#11](https://github.com/darg-labs/ettle/issues/11)).
- Approval is CLI-only. On Windows the jsonl store has no file lock
  ([#4](https://github.com/darg-labs/ettle/issues/4)).
- Not on PyPI or Homebrew yet; the Homebrew formula is a draft.

[Unreleased]: https://github.com/darg-labs/ettle/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/darg-labs/ettle/releases/tag/v0.1.0
