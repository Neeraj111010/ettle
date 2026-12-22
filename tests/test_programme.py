"""Several projects as one programme: cross-project gates, interfaces, the roll-up."""

import json
import shutil
import subprocess
import sys

import pytest
from pydantic import ValidationError

from ettle import ops, policy
from ettle.cli import main
from ettle.errors import EttleError
from ettle.gates import GateFile, check_gate, load_gates
from ettle.mcp import Server
from ettle.programme import Programme
from ettle.workspace import Workspace

from .conftest import REPO

PROGRAMME = REPO / "examples" / "robot-cell-programme"
INTEG = "system-integration"


@pytest.fixture
def prog(tmp_path, monkeypatch) -> Workspace:
    dst = tmp_path / "prog"
    shutil.copytree(PROGRAMME, dst, ignore=shutil.ignore_patterns("state", "__pycache__"))
    monkeypatch.setenv("ETTLE_NOW", "2027-03-01T12:00:00Z")
    monkeypatch.delenv("ETTLE_ROOT", raising=False)
    return Workspace(dst)


def field_gate(ws):
    return ops.gate_check(ws, INTEG, to_phase="field")["results"][0]


def item(res, iid):
    return next(i for i in res["items"] if i["id"] == iid)


def test_can_we_start_the_system_field_test(prog):
    res = field_gate(prog)
    assert not res["passed"] and res["cross_project"]
    assert res["blocking"] == ["subsystems-released", "interfaces-verified", "no-open-high-hazards"]
    sub = item(res, "subsystems-released")
    assert sub["projects"] == ["cell-hardware", "fleet-ops", "pick-skill"]
    assert [m["ref"] for m in sub["missing"]] == ["project:fleet-ops", "project:pick-skill"]
    pick = sub["missing"][1]["near_misses"][0]
    assert pick["ref"] == "pick-skill/bench-evidence" and "requirement:SK-03" in pick["why_not"][0]
    hz = item(res, "no-open-high-hazards")
    assert [m["ref"] for m in hz["missing"]] == ["system-integration/hazard:HZ-02"]


def test_fixing_a_subsystem_changes_the_system_answer(prog, monkeypatch):
    before = field_gate(prog)
    monkeypatch.setenv("ETTLE_NOW", "2027-03-01T13:00:00Z")
    ops.record(prog, "pick-skill", "test_run", "BEN-S02",
               {"stage": "bench", "requirements": ["SK-03"], "result": "pass", "evidence": ["reports/ben-s02.html"]}, "skill-lead")
    ops.record(prog, "fleet-ops", "issue", "OPS-11", {"blocked": False}, "ops-lead")
    ops.record(prog, "system-integration", "hazard", "HZ-02", {"status": "mitigated"}, "safety-lead")
    after = field_gate(prog)
    assert item(after, "subsystems-released")["passed"] and item(after, "no-open-high-hazards")["passed"]
    assert after["blocking"] == ["interfaces-verified"]
    assert after["evidence_digest"] != before["evidence_digest"]  # what other projects hold is part of the evidence


def test_need_go_and_phase_selectors(prog):
    p = Programme(prog)
    gf = GateFile.model_validate({"phases": ["a", "b"], "gates": [{"id": "g", "from": "a", "to": "b", "requires": [
        {"id": "released-go", "say": "x", "projects": {"select": ["cell-hardware", "pick-skill"], "gate": "bench-exit", "need": "go"}},
        {"id": "in-phase", "say": "y", "projects": {"select": "*", "phase": ["released", "integration"]}},
    ]}]})
    res = check_gate(p.state(INTEG), gf, "g", ops.parse_as_of("2027-03-01"), programme=p, project=INTEG)
    go = item(res, "released-go")
    assert [m["ref"] for m in go["missing"]] == ["project:pick-skill"] and "no go decision" in go["missing"][0]["what"]
    ph = item(res, "in-phase")
    assert sorted(m["ref"] for m in ph["missing"]) == ["project:fleet-ops", "project:pick-skill"]


def test_cross_project_items_need_the_workspace_and_known_projects(prog):
    gates = load_gates(prog.project_dir(INTEG) / "gates.yaml")
    st = Programme(prog).state(INTEG)
    with pytest.raises(EttleError):
        check_gate(st, gates, "system-field-test", ops.parse_as_of("2027-03-01"))
    gf = GateFile.model_validate({"phases": ["a", "b"], "gates": [{"id": "g", "from": "a", "to": "b", "requires": [
        {"id": "x", "say": "x", "projects": {"select": ["nope"], "gate": "bench-exit"}}]}]})
    with pytest.raises(EttleError) as e:
        check_gate(st, gf, "g", ops.parse_as_of("2027-03-01"), programme=Programme(prog), project=INTEG)
    assert e.value.code == "not_found"


def test_bad_projects_items_are_rejected():
    for spec in ({"gate": "x"}, {"select": "*"}, {"select": "*", "gate": "x", "phase": "y"}, {"select": "*", "gate": "x", "need": "maybe"}):
        with pytest.raises(ValidationError):
            GateFile.model_validate({"phases": ["a", "b"], "gates": [{"id": "g", "from": "a", "to": "b",
                                                                      "requires": [{"id": "i", "say": "s", "projects": spec}]}]})


def test_a_cycle_between_projects_is_reported_not_followed(prog):
    for slug, other in (("fleet-ops", "pick-skill"), ("pick-skill", "fleet-ops")):
        g = prog.project_dir(slug) / "gates.yaml"
        g.write_text(g.read_text() + f"      - id: other\n        say: the other one passes\n"
                                     f"        projects: {{select: [{other}], gate: bench-exit}}\n")
    p = Programme(Workspace(prog.root))
    d = ops.parse_as_of("2027-03-01")
    assert not p.gate_result("fleet-ops", "bench-exit", d)["passed"]
    inner = item(p.gate_result("pick-skill", "bench-exit", d), "other")
    assert "depends on itself" in json.dumps(inner)


def test_interface_records_and_cross_refs(prog, capsys):
    if1 = ops.show(prog, INTEG, "interface:IF-01")["fields"]
    assert if1["a"] == "pick-skill" and if1["exchanges"][0] == "joint targets at 250 Hz"
    assert if1["verified_by"] == ["cell-hardware/test_run:BEN-C03"]
    assert main(["doctor", "--root", str(prog.root), "--json"]) == 0
    assert not [p for r in json.loads(capsys.readouterr().out)["data"]["projects"] for p in r["data_problems"]]
    ops.record(prog, INTEG, "interface", "IF-02", {"verified_by": ["fleet-ops/test_run:NOPE"]}, "lead")
    main(["doctor", "--root", str(prog.root), "--json"])
    probs = [p for r in json.loads(capsys.readouterr().out)["data"]["projects"] for p in r["data_problems"]]
    assert probs == [{"ref": "interface:IF-02", "problem": "dangling_ref", "detail": "fleet-ops/test_run:NOPE"}]


def test_programme_status(prog):
    s = ops.programme_status(prog)
    assert s["programme"] == "Bracket cell programme" and s["as_of"] == "2027-03-01"
    phases = {p["project"]: p["phase"] for p in s["projects"]}
    assert phases == {"cell-hardware": "released", "fleet-ops": "bench", "pick-skill": "bench", "system-integration": "integration"}
    assert s["interfaces"]["by_status"] == {"agreed": 1, "implemented": 1, "verified": 1}
    assert [i["ref"] for i in s["interfaces"]["not_verified"]] == ["system-integration/interface:IF-02", "system-integration/interface:IF-03"]
    gates = {(c["project"], c["gate"]): c for c in s["cross_project_gates"]}
    assert gates[(INTEG, "system-field-test")]["depends_on"] == ["cell-hardware", "fleet-ops", "pick-skill"]
    assert [p["open_proposals"] for p in s["projects"] if p["project"] == INTEG] == [1]


def test_status_all_cli_and_mcp(prog, capsys):
    root = str(prog.root)
    assert main(["status", "--all", "--root", root]) == 0
    out = capsys.readouterr().out
    assert "| pick-skill | subsystem | bench | bench-exit | no | bench-evidence |" in out
    assert main(["status", "--root", root, "--json"]) == 2
    capsys.readouterr()
    res = Server(root).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "programme_status", "arguments": {}}})
    assert res["result"]["structuredContent"]["interfaces"]["total"] == 3


def test_reimporting_the_jira_read_is_a_no_op(prog):
    f = prog.project_dir("fleet-ops") / "imports" / "jira-ops-2027-03-01.records.json"
    records, source, _ = ops.read_import_file(str(f))
    r = ops.import_batch(prog, "fleet-ops", records, source, "again", "agent:a")
    assert r["proposal"] is None and r["unchanged"] == 5


def test_pending_chat_decision_is_waiting_for_a_person(prog, human):
    (p,) = policy.list_proposals(prog, INTEG, "open")
    assert p.action == "batch" and p.payload["source"]["connector"] == "slack"
    policy.approve(prog, INTEG, p.id, "safety-lead", ops.parse_as_of("2027-03-01"))
    ev = ops.show(prog, INTEG, "evidence:EV-SLACK-2027-02-27")
    assert ev["fields"]["type"] == "decision" and ev["provenance"][0]["connector"] == "slack"
    assert "evidence:EV-SLACK-2027-02-27" in ops.show(prog, INTEG, "hazard:HZ-02")["referenced_by"]


def test_new_project_from_the_subsystem_template(tmp_path, capsys):
    d = tmp_path / "repo"
    main(["init", str(d)])
    assert main(["new", "gripper", "--template", "subsystem", "--role", "subsystem", "--root", str(d)]) == 0
    assert main(["new", "integration", "--template", "system-integration", "--role", "integration", "--root", str(d)]) == 0
    capsys.readouterr()
    main(["gate", "check", "integration", "--root", str(d), "--json"])
    res = json.loads(capsys.readouterr().out)["data"]["results"][0]
    sub = next(i for i in res["items"] if i["id"] == "subsystems-released")
    assert sub["projects"] == ["gripper"] and not sub["passed"]


def test_committed_programme_snapshots_are_current():
    for slug in ("cell-hardware", "pick-skill", "fleet-ops", INTEG):
        p = subprocess.run([sys.executable, "-m", "ettle", "--root", str(PROGRAMME), "status", slug, "--json"],
                           check=True, capture_output=True, text=True)
        committed = json.loads((PROGRAMME / "projects" / slug / "state" / "snapshot.json").read_text())
        assert committed == json.loads(p.stdout)["data"], f"run: python {PROGRAMME.name}/rebuild_history.py ({slug})"
    p = subprocess.run([sys.executable, "-m", "ettle", "--root", str(PROGRAMME), "status", "--all", "--json"],
                       check=True, capture_output=True, text=True)
    committed = json.loads((PROGRAMME / "state" / "programme.json").read_text())
    assert committed == json.loads(p.stdout)["data"], "run: ettle status --all --write"


def test_need_go_passes_after_the_upstream_decision(prog, human, monkeypatch):
    gf = GateFile.model_validate({"phases": ["a", "b"], "gates": [{"id": "g", "from": "a", "to": "b", "requires": [
        {"id": "ops-released", "say": "x", "projects": {"select": ["fleet-ops"], "gate": "bench-exit", "need": "go"}}]}]})
    d = ops.parse_as_of("2027-03-01")
    def check():
        p = Programme(Workspace(prog.root))
        return check_gate(p.state(INTEG), gf, "g", d, programme=p, project=INTEG)
    before = check()
    assert not before["passed"] and "no go decision" in before["items"][0]["missing"][0]["what"]
    monkeypatch.setenv("ETTLE_NOW", "2027-03-01T13:00:00Z")
    ops.record(prog, "fleet-ops", "issue", "OPS-11", {"blocked": False}, "ops-lead")
    monkeypatch.setenv("ETTLE_NOW", "2027-03-01T14:00:00Z")
    ev = policy.decision_event(prog, "fleet-ops", "bench-exit", "go", "ops-lead", "bench done", d)
    prog.store("fleet-ops").append_events([ev])
    after = check()
    assert after["passed"] and after["evidence_digest"] != before["evidence_digest"]


def test_doctor_reports_dependency_cycles_and_unknown_projects(prog, capsys):
    cfg = prog.project_dir("cell-hardware") / "project.yaml"
    cfg.write_text(cfg.read_text().replace("role: subsystem\n", "role: subsystem\ndepends_on: [system-integration, gearbox]\n"))
    main(["doctor", "--root", str(prog.root), "--json"])
    data = json.loads(capsys.readouterr().out)["data"]
    assert not data["healthy"]
    rep = {r["project"]: r for r in data["projects"]}
    probs = rep["cell-hardware"]["dependency_problems"]
    assert "depends_on names gearbox, which is not a project" in probs
    assert any(p.startswith("dependency cycle: ") and "system-integration" in p for p in probs)
    assert rep["system-integration"]["depends_on"] == ["cell-hardware", "fleet-ops", "pick-skill"]


def test_interface_spec_change_is_flagged_and_verification_is_shown(prog, monkeypatch):
    doc = ops.show(prog, INTEG, "document:docs/interfaces.md")["fields"]
    monkeypatch.setenv("ETTLE_NOW", "2027-03-01T13:00:00Z")
    ops.record(prog, INTEG, "interface", "IF-03", {"spec": "document:docs/interfaces.md", "spec_sha256": "0" * 64}, "lead")
    att = [a for a in ops.status(prog, INTEG)["attention"] if a["ref"] == "interface:IF-03"]
    assert att and "changed since it was agreed" in att[0]["what"]
    ops.record(prog, INTEG, "interface", "IF-03", {"spec_sha256": doc["sha256"]}, "lead")
    assert not [a for a in ops.status(prog, INTEG)["attention"] if a["ref"] == "interface:IF-03"]
    v = ops.show(prog, INTEG, "interface:IF-01")["verification"]
    assert v == [{"ref": "cell-hardware/test_run:BEN-C03", "found": True, "stage": "bench", "result": "pass", "run_on": "2027-02-19"}]


def test_programme_attention_is_merged_sorted_and_limited(prog):
    s = ops.programme_status(prog, limit=2)
    assert s["attention_total"] == 3 and len(s["attention"]) == 2
    assert [a["level"] for a in s["attention"]] == ["high", "medium"]
