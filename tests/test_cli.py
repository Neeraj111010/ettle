import json

from ettle.cli import main

from .conftest import SLUG


def run(capsys, *args):
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_json_envelope_and_exit_codes(example, capsys):
    root = str(example.root)
    code, out, _ = run(capsys, "status", SLUG, "--root", root, "--json")
    env = json.loads(out)
    assert code == 0 and env["ok"] and env["schema_version"] == 1 and env["data"]["phase"] == "bench"
    code, out, _ = run(capsys, "--json", "--root", root, "show", SLUG, "hazard:NOPE")
    assert code == 3 and json.loads(out)["error"]["code"] == "not_found"
    code, _, _ = run(capsys, "gate", "check", SLUG, "field-test", "--root", root, "--exit-code")
    assert code == 7
    code, out, _ = run(capsys, "gate", "decide", SLUG, "field-test", "--decision", "go", "--by", "lead", "--root", root, "--json")
    assert code == 4 and json.loads(out)["error"]["code"] == "conflict"


def test_record_query_and_waive(example, capsys):
    root = str(example.root)
    code, out, _ = run(capsys, "record", SLUG, "calibration", "CAL-107", "--set", "robot=kp-03", "--set", "type=imu",
                       "--set", "result=pass", "--set", "valid_until=2027-06-01", "--by", "lead", "--root", root, "--json")
    assert code == 0 and json.loads(out)["data"]["problems"] == []
    code, out, _ = run(capsys, "query", SLUG, "calibration", "--where", "robot=kp-03", "--where", "type=imu", "--root", root, "--json")
    assert json.loads(out)["data"]["total"] == 2
    code, out, _ = run(capsys, "gate", "waive", SLUG, "field-test", "no-open-high-hazards", "--by", "l", "--reason", "r", "--root", root, "--json")
    assert code == 4 and json.loads(out)["error"]["code"] == "policy_denied"


def test_init_new_and_agents_md(tmp_path, capsys):
    d = tmp_path / "repo"
    assert run(capsys, "init", str(d))[0] == 0
    for f in ("ettle.yaml", "policy.yaml", "AGENTS.md", ".gitattributes", ".gitignore"):
        assert (d / f).exists(), f
    first = (d / "AGENTS.md").read_text()
    run(capsys, "init", str(d))
    assert (d / "AGENTS.md").read_text() == first  # idempotent
    assert run(capsys, "new", "arm-cell", "--root", str(d))[0] == 0
    code, out, _ = run(capsys, "gate", "check", "arm-cell", "--root", str(d), "--json")
    assert json.loads(out)["data"]["results"][0]["gate"] == "build-start"
    code, out, _ = run(capsys, "sync", "arm-cell", "--root", str(d), "--json")
    assert code == 0


def test_schema_export(tmp_path, capsys):
    assert run(capsys, "schema", "--out", str(tmp_path))[0] == 0
    s = json.loads((tmp_path / "hazard.schema.json").read_text())
    assert "severity" in s["properties"]


def test_doctor_and_audit(example, capsys):
    root = str(example.root)
    code, out, _ = run(capsys, "doctor", "--root", root, "--json")
    assert code == 0 and json.loads(out)["data"]["healthy"]
    assert run(capsys, "audit", "verify", SLUG, "--root", root)[0] == 0


def test_missing_csv_id_warnings_in_sync_and_doctor(example, capsys):
    root = str(example.root)
    path = example.project_dir(SLUG) / "robots.csv"
    original = path.read_text()
    line = len(original.splitlines()) + 1
    path.write_text(original.rstrip("\n") + "\n,missing\n")
    warning = f'robots.csv:{line}: no value in id column "id"'
    for command in ("sync", "doctor"):
        code, out, _ = run(capsys, command, SLUG, "--root", root)
        assert code == 0 and warning in out
        code, out, _ = run(capsys, command, SLUG, "--root", root, "--json")
        assert code == 0
        data = json.loads(out)["data"]
        if command == "sync":
            assert data["written"] == 0
            robots = next(s for s in data["sources"] if s["name"] == "robots")
            assert robots["records"] == 3
            assert robots["warnings"] == [warning]
        else:
            assert data["projects"][0]["source_warnings"]["robots"] == [warning]


def test_show_log_and_projects(example, capsys):
    root = str(example.root)

    # show: existing object, JSON and text modes
    code, out, _ = run(capsys, "show", SLUG, "requirement:REQ-01", "--root", root)
    assert code == 0
    assert "REQ-01" in out

    code, out, _ = run(capsys, "show", SLUG, "requirement:REQ-01", "--root", root, "--json")
    assert code == 0
    assert "REQ-01" in out

    # log: filter by kind, date and limit
    code, out, _ = run(
        capsys, "log", SLUG, "--kind", "gate", "--since", "2027-01-01",
        "--limit", "2", "--root", root,
    )
    assert code == 0
    assert "gate" in out.lower()

    code, out, _ = run(
        capsys, "log", SLUG, "--kind", "gate", "--since", "2027-01-01",
        "--limit", "2", "--root", root, "--json",
    )
    assert code == 0
    assert json.loads(out)["data"]["total"] <= 2

    # projects: text and JSON modes
    code, out, _ = run(capsys, "projects", "--root", root)
    assert code == 0
    assert SLUG in out

    code, out, _ = run(capsys, "projects", "--root", root, "--json")
    assert code == 0
    assert SLUG in out


def test_sync_source_dry_run_does_not_write(example, capsys):
    root = str(example.root)
    project_dir = example.project_dir(SLUG)
    events_path = project_dir / "events.jsonl"
    watermarks_path = project_dir / "watermarks.json"

    events_before = events_path.read_bytes()
    watermarks_before = watermarks_path.read_bytes() if watermarks_path.exists() else None

    # Text mode
    code, out, _ = run(
        capsys, "sync", SLUG, "--source", "robots", "--dry-run", "--root", root,
    )
    assert code == 0
    assert "robots" in out

    # JSON mode
    code, out, _ = run(
        capsys, "sync", SLUG, "--source", "robots", "--dry-run",
        "--root", root, "--json",
    )
    assert code == 0
    data = json.loads(out)["data"]
    assert data["dry_run"] is True
    assert data["written"] == 0
    assert data["sources"][0]["name"] == "robots"

    # A dry run must not change either persistent file.
    assert events_path.read_bytes() == events_before
    watermarks_after = watermarks_path.read_bytes() if watermarks_path.exists() else None
    assert watermarks_after == watermarks_before


def test_gate_list_and_query_include_retired(example, capsys):
    root = str(example.root)

    # gate list: text and JSON
    code, out, _ = run(capsys, "gate", "list", SLUG, "--root", root)
    assert code == 0
    assert "build-start" in out

    code, out, _ = run(capsys, "gate", "list", SLUG, "--root", root, "--json")
    assert code == 0
    assert "build-start" in out

    # query --include-retired: text and JSON
    code, out, _ = run(
        capsys, "query", SLUG, "hazard", "--include-retired", "--root", root,
    )
    assert code == 0
    assert "HAZ-01" in out

    code, out, _ = run(
        capsys, "query", SLUG, "hazard", "--include-retired",
        "--root", root, "--json",
    )
    assert code == 0
    assert json.loads(out)["data"]["total"] >= 1


def test_proposals_list_status(example, capsys):
    root = str(example.root)

    # Text mode
    code, out, _ = run(
        capsys, "proposals", "list", SLUG, "--status", "open", "--root", root,
    )
    assert code == 0
    assert "pr-ca5633c88b87" in out

    # JSON mode
    code, out, _ = run(
        capsys, "proposals", "list", SLUG, "--status", "open",
        "--root", root, "--json",
    )
    assert code == 0
    data = json.loads(out)["data"]
    assert len(data) >= 1



def test_gate_verify_becomes_stale_after_evidence_changes(example, capsys):
    root = str(example.root)
    events_path = example.project_dir(SLUG) / "events.jsonl"

    # Remove the fixture's historical gate decisions so this test can
    # independently record a fresh go decision for build-start.
    lines = events_path.read_text().splitlines()
    events_path.write_text(
        "\n".join(
            line for line in lines
            if json.loads(line).get("kind") != "gate"
        ) + "\n"
    )

    # The gate should pass before we record the decision.
    code, out, _ = run(
        capsys, "gate", "check", SLUG, "build-start",
        "--root", root, "--json",
    )
    assert code == 0
    assert json.loads(out)["data"]["passed"] is True

    # Record a go decision against the passing evidence.
    code, out, _ = run(
        capsys, "gate", "decide", SLUG, "build-start",
        "--decision", "go", "--by", "lead",
        "--root", root, "--json",
    )
    assert code == 0

    # Verification should initially report that the decision is not stale.
    code, out, _ = run(
        capsys, "gate", "verify", SLUG, "build-start",
        "--root", root, "--json",
    )
    assert code == 0
    data = json.loads(out)["data"]
    assert data["stale"] is False

    # Change a critical part to another acceptable status.
    # Evidence changes, but the gate should still pass.
    code, out, _ = run(
        capsys, "record", SLUG, "part", "KP-CH-01",
        "--set", "status=ordered",
        "--by", "lead", "--root", root, "--json",
    )
    assert code == 0

    # The decision should remain valid because the gate still passes.
    code, out, _ = run(
        capsys, "gate", "verify", SLUG, "build-start",
        "--root", root, "--json",
    )
    assert code == 0
    data = json.loads(out)["data"]
    assert data["evidence_changed"] is True
    assert data["still_passes"] is True
    assert data["stale"] is False

    # Change a critical part so build-start no longer passes.
    code, out, _ = run(
        capsys, "record", SLUG, "part", "KP-CH-01",
        "--set", "status=not_ordered",
        "--by", "lead", "--root", root, "--json",
    )
    assert code == 0

    # The old go decision must now be stale.
    code, out, _ = run(
        capsys, "gate", "verify", SLUG, "build-start",
        "--root", root, "--json",
    )
    assert code == 0
    data = json.loads(out)["data"]
    assert data["evidence_changed"] is True
    assert data["still_passes"] is False
    assert data["stale"] is True
