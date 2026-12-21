# AGENTS.md

ettle is typed, git-native project state for robotics: an append-only event
log, lifecycle objects folded from it, read-only connectors, gate checks, a JSON
CLI and an MCP server. Design: [docs/design.md](docs/design.md).

## Commands

These match `.github/workflows/ci.yml`:

- Install: `pip install -e ".[test]"`
- Lint: `ruff check src tests examples`
- Test: `pytest -q` (grite tests need `grite` on `PATH`; CI sets `ETTLE_REQUIRE_GRITE=1`)
- Example: `ettle --root examples/delivery-pilot gate check kerbside-pilot --to field`

## Layout

- `src/ettle/model.py`: the Event and the lifecycle kinds (pydantic)
- `src/ettle/fold.py`: events to state; `where.py`: conditions; `gates.py`: gate checks
- `src/ettle/store/`: `jsonl` and `grite` backends behind one interface
- `src/ettle/connectors/`: `docs`, `csv`, `bom`, `github` (all read-only)
- `src/ettle/sync.py`, `snapshot.py`, `policy.py` (proposals, approval, audit), `work.py` (grite work items)
- `src/ettle/ops.py`: operations shared by `cli.py` and `mcp.py`
- `src/ettle/templates/`: gate templates, `SKILL.md`, the `AGENTS.md` snippet
- `integrations/`: Claude Code plugin and Codex instructions; `packaging/`: Homebrew draft
- `examples/delivery-pilot/`: a fictional project; `schema/`: exported JSON Schema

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
- No real project data anywhere: examples and fixtures are invented.

## Picking work

Issues are on the [roadmap](ROADMAP.md) and the
[Darg Labs board](https://github.com/orgs/darg-labs/projects/1). Comment on an
issue to claim it. One issue per PR.
