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
