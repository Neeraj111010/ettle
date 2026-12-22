# AGENTS.md

ettle is the project and system-integration hub of a robotics programme:
typed, git-native state per project (an append-only event log, lifecycle
objects folded from it), read-only connectors, batch imports of what coding
agents read with their own connectors, gate checks that can span projects, a
JSON CLI and an MCP server. Design: [docs/design.md](docs/design.md).

## Commands

These match `.github/workflows/ci.yml`:

- Install: `pip install -e ".[test]"`
- Lint: `ruff check src tests examples`
- Test: `pytest -q` (grite tests need `grite` on `PATH`; CI sets `ETTLE_REQUIRE_GRITE=1`)
- Example: `ettle --root examples/delivery-pilot gate check kerbside-pilot --to field`
- Programme example: `ettle --root examples/robot-cell-programme gate check system-integration --to field`
  (rebuild its history with `python examples/robot-cell-programme/rebuild_history.py`)

## Layout

- `src/ettle/model.py`: the Event and the lifecycle kinds (pydantic)
- `src/ettle/fold.py`: events to state; `where.py`: conditions; `gates.py`: gate checks
- `src/ettle/store/`: `jsonl` and `grite` backends behind one interface
- `src/ettle/connectors/`: `docs`, `csv`, `bom`, `github`, `worldir`, `graith` (all read-only)
- `src/ettle/importers/`: worldir and graith outputs to records (pure functions)
- `src/ettle/programme.py`: cross-project state, gates and the programme roll-up
- `src/ettle/sync.py`, `snapshot.py`, `policy.py` (proposals, batches, approval, audit), `work.py` (grite work items)
- `src/ettle/ops.py`: operations shared by `cli.py` and `mcp.py`
- `src/ettle/templates/`: gate templates, `SKILL.md`, the `AGENTS.md` snippet
- `integrations/`: Claude Code plugin and Codex instructions; `packaging/`: Homebrew draft
- `examples/delivery-pilot/`: a fictional project; `examples/robot-cell-programme/`: a fictional
  four-project programme; `schema/`: exported JSON Schema
- `tests/fixtures/agent_connectors/`: connector-shaped inputs; `tests/recipes.py`: the mapping recipes as code

## Conventions

- JSON output goes through `ettle.errors.ok/fail`; error codes and exit codes in
  `errors.py` are stable. Do not rename them.
- Connectors never write to their sources; `normalize` stays pure.
- Agents never get a direct write path: MCP write tools only call `policy.propose`.
- State is a fold in `(ts, id)` order; never depend on file order.
- `integrations/claude-code/skills/ettle/SKILL.md` and
  `integrations/codex/AGENTS.snippet.md` are copies of files in
  `src/ettle/templates/`; a test checks they match.
- Regenerate `schema/` and the example snapshot when you change them (see CONTRIBUTING.md).
- No real project data anywhere: examples and fixtures are invented, or are
  outputs of public Darg Labs tools on their own sample parts.
- Imports never invent fields: a recipe maps only what the source says.

## Picking work

Issues are on the [roadmap](ROADMAP.md) and the
[Darg Labs board](https://github.com/orgs/darg-labs/projects/1). Comment on an
issue to claim it. One issue per PR.
