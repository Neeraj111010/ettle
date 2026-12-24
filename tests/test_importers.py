"""Importers for worldir and graith JSON, tested on the tools' real output."""

import json
import shutil

import pytest

from ettle import importers, ops, policy
from ettle.errors import EttleError
from ettle.model import validate_object
from ettle.sync import sync
from ettle.workspace import Workspace

from .conftest import REPO, SLUG

DARG = REPO / "tests" / "fixtures" / "darg"
CELL = DARG / "worldir" / "plate_bracket.cell.json"
DFM = DARG / "worldir" / "bearing_housing.dfm.json"
RUS = DARG / "graith" / "rus-warehouse-scripted.warehousesafe-shielded.json"
LLM = DARG / "graith" / "haud-llm-planner-warehouse.warehousesafe-llm-shielded.json"
PASS_IF = {"success_pct": {"gte": 95}, "violation_pct": {"lte": 0}}


def load(p):
    return json.loads(p.read_text())


def by_ref(records):
    return {f"{r['kind']}:{r['id']}": r["fields"] for r in records}


def test_every_record_is_valid():
    for path, opts in ((CELL, {"priority": "must", "verification": ["bench"]}), (DFM, {}), (RUS, {"pass_if": PASS_IF}), (LLM, {})):
        for r in importers.convert("auto", load(path), opts, path.name):
            assert validate_object(r["kind"], r["id"], r["fields"]) == [], (path.name, r["id"])


def test_worldir_cell_gives_draft_requirements_and_keeps_abstentions():
    recs = by_ref(importers.convert("worldir", load(CELL), {}, "worldir/plate_bracket.cell.json"))
    assert set(recs) == {"requirement:PLATE-BRACKET-REACH", "requirement:PLATE-BRACKET-REPEATABILITY",
                         "requirement:PLATE-BRACKET-DOF", "requirement:PLATE-BRACKET-DRIVERS", "evidence:PLATE-BRACKET-CELL"}
    reach = recs["requirement:PLATE-BRACKET-REACH"]
    assert reach["value"] == 24.804234 and reach["unit"] == "mm" and reach["status"] == "draft"
    assert "priority" not in reach and "verification" not in reach  # worldir does not say; ettle does not guess
    ev = recs["evidence:PLATE-BRACKET-CELL"]
    assert ev["type"] == "cad_analysis" and ev["uri"] == "worldir/plate_bracket.cell.json"
    assert {a["what"] for a in ev["abstentions"]} == {"payload", "collision, reachability and grasp"}
    assert "requirement:PLATE-BRACKET-PAYLOAD" not in recs  # payload_g is null: withheld, not invented
    assert len(ev["supports"]) == 4


def test_worldir_options_and_prefix():
    recs = importers.convert("worldir", load(CELL), {"id_prefix": "CELL", "priority": "must", "verification": "bench"})
    req = recs[0]
    assert req["id"] == "CELL-REACH" and req["fields"]["priority"] == "must" and req["fields"]["verification"] == ["bench"]


def test_worldir_dfm_report():
    (rec,) = importers.convert("worldir", load(DFM), {"supports": ["part:HOUSING"]})
    f = rec["fields"]
    assert rec["id"] == "BEARING-HOUSING-DFM" and f["type"] == "dfm_report"
    assert (f["total"], f["blocking"], f["advisory"]) == (1, 0, 1)
    assert f["findings"][0]["rule"] == "edge-distance" and f["supports"] == ["part:HOUSING"]


def test_unknown_worldir_schema():
    with pytest.raises(EttleError):
        importers.convert("worldir", {"schema": "worldir.ops.v1"}, {})


def test_graith_receipt_with_criteria():
    raw = RUS.read_bytes()
    recs = by_ref(importers.convert("graith", json.loads(raw), {"pass_if": PASS_IF, "requirements": ["SK-01"]},
                                    "receipts/r.json", raw))
    tid = "rus-warehouse-scripted-warehousesafe-shielded-0.1.0"
    tr = recs[f"test_run:{tid}"]
    assert tr["stage"] == "sim" and tr["result"] == "pass" and tr["run_on"] == "2026-12-21"
    assert tr["metrics"]["success_pct"] == 100.0 and tr["requirements"] == ["SK-01"]
    assert [c["ok"] for c in tr["criteria"]] == [True, True]
    ev = recs[f"evidence:{tid}-receipt"]
    assert ev["type"] == "eval_receipt" and len(ev["sha256"]) == 64 and ev["supports"] == [f"test_run:{tid}"]


def test_graith_failing_criteria_say_why():
    tr = importers.convert("graith", load(LLM), {"pass_if": PASS_IF})[0]["fields"]
    assert tr["result"] == "fail"
    bad = [c for c in tr["criteria"] if not c["ok"]]
    assert bad[0]["metric"] == "success_pct" and "at least 95" in bad[0]["why_not"]
    assert tr["origin"] == "imported"


def test_graith_without_criteria_is_inconclusive():
    tr = importers.convert("graith", load(RUS), {})[0]["fields"]
    assert tr["result"] == "inconclusive" and "pass_if" in tr["notes"]


def test_graith_options_per_evaluation():
    opts = {"pass_if": {"warehousesafe-shielded": {"success_pct": {"gte": 95}}}, "requirements": {"warehousesafe-shielded": ["SK-01"]}}
    tr = importers.convert("graith", load(RUS), opts)[0]["fields"]
    assert tr["result"] == "pass" and tr["requirements"] == ["SK-01"]
    other = importers.convert("graith", load(RUS), {"pass_if": {"other-eval": {"success_pct": {"gte": 95}}}})[0]["fields"]
    assert other["result"] == "inconclusive"
    typo = importers.convert("graith", load(RUS), {"pass_if": {"sucess_pct": {"gte": 95}}})[0]["fields"]
    assert typo["result"] == "fail" and "missing" in typo["criteria"][0]["why_not"]


def _has_toml():
    try:
        import tomllib  # noqa: F401
    except ModuleNotFoundError:
        try:
            import tomli  # noqa: F401
        except ModuleNotFoundError:
            return False
    return True


@pytest.mark.skipif(not _has_toml(), reason="needs tomllib (Python 3.11+) or tomli")
def test_graith_bundle_gives_a_model_and_linked_test_runs(example):
    bundle = DARG / "graith" / "bundle" / "rus-warehouse-scripted"
    shutil.copytree(bundle, example.project_dir(SLUG) / "skill")
    cfg = example.project_dir(SLUG) / "project.yaml"
    cfg.write_text(cfg.read_text() + "  - {name: skill, type: graith, path: skill, pass_if: {violation_pct: {lte: 0}}}\n")
    ws = Workspace(example.root)
    sync(ws, SLUG, "skill")
    model = ops.show(ws, SLUG, "model:rus-warehouse-scripted-0.1.0")["fields"]
    assert model["version"] == "0.1.0" and model["policy_kind"] == "scripted" and model["uri"] == "skill"
    tr = ops.show(ws, SLUG, "test_run:rus-warehouse-scripted-warehousesafe-shielded-0.1.0")["fields"]
    assert tr["model"] == "rus-warehouse-scripted-0.1.0" and tr["result"] == "pass" and tr["headline"] == "success_pct"
    assert tr["evidence"] == ["skill/receipts/warehousesafe-shielded.json"]
    assert sync(Workspace(example.root), SLUG, "skill", dry_run=True)["would_write"] == 0


def test_not_a_receipt():
    with pytest.raises(EttleError):
        importers.convert("graith", {"graith_receipt": "9"}, {})
    with pytest.raises(EttleError):
        importers.convert("auto", {"hello": 1}, {})


def test_import_file_goes_through_a_batch(example, human, capsys):
    from ettle.cli import main

    example.policy_path().write_text(policy.DEFAULT_POLICY_YAML)
    code = main(["import", SLUG, "--file", str(RUS), "--format", "graith", "--uri", "receipts/rus.json",
                 "--opt", "pass_if={success_pct: {gte: 95}, violation_pct: {lte: 0}}", "--opt", "requirements=[REQ-07]",
                 "--root", str(example.root), "--json"])
    data = json.loads(capsys.readouterr().out)["data"]
    assert code == 0 and data["format"] == "graith" and data["proposal"]["payload"]["source"]["connector"] == "graith"
    assert "withheld" not in data
    policy.approve(example, SLUG, data["proposal"]["id"], "lead", ops.parse_as_of("2027-03-01"))
    tr = ops.show(example, SLUG, "test_run:rus-warehouse-scripted-warehousesafe-shielded-0.1.0")
    assert tr["fields"]["result"] == "pass" and tr["provenance"][0]["uri"] == "receipts/rus.json"


def test_mcp_propose_import(example):
    from ettle.mcp import Server

    srv = Server(str(example.root))
    args = {"project": SLUG, "format": "worldir", "payload": load(CELL), "uri": "worldir/plate_bracket.cell.json",
            "rationale": "cell requirements from the product CAD", "retrieved_at": "2027-02-01T10:00:00Z"}
    res = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "propose_import", "arguments": args}})["result"]
    assert not res["isError"], res
    p = res["structuredContent"]["proposal"]
    assert len(p["payload"]["records"]) == 5 and p["payload"]["source"]["connector"] == "worldir"
    assert example.store(SLUG).read("audit")[-1]["tool"] == "propose_import"
    assert {w["what"] for w in res["structuredContent"]["withheld"]} == {"payload", "collision, reachability and grasp"}


def test_worldir_and_graith_sources_sync_and_resync_as_no_ops(example):
    pdir = example.project_dir(SLUG)
    (pdir / "cad").mkdir()
    shutil.copy(CELL, pdir / "cad")
    shutil.copy(DFM, pdir / "cad")
    shutil.copy(RUS, pdir / "receipt.json")
    cfg = pdir / "project.yaml"
    cfg.write_text(cfg.read_text() + "  - {name: cad, type: worldir, path: cad, verification: [bench]}\n"
                   "  - {name: evals, type: graith, path: receipt.json, pass_if: {violation_pct: {lte: 0}}}\n")
    ws = Workspace(example.root)
    first = {s["name"]: s for s in sync(ws, SLUG, "cad")["sources"]} | {s["name"]: s for s in sync(ws, SLUG, "evals")["sources"]}
    assert first["cad"]["upserts"] == 6 and first["evals"]["upserts"] == 2
    assert ops.show(ws, SLUG, "evidence:BEARING-HOUSING-DFM")["fields"]["advisory"] == 1
    assert sync(Workspace(example.root), SLUG, dry_run=True)["would_write"] == 0
    (pdir / "cad" / DFM.name).unlink()
    again = sync(Workspace(example.root), SLUG, "cad")
    assert again["sources"][0]["retired"] == 1


# --- haud run reports ---------------------------------------------------------

SHIELDED = DARG / "haud" / "field8-random-shielded.json"
UNSHIELDED = DARG / "haud" / "field8-random-unshielded.json"


def test_haud_report_becomes_shield_report_evidence():
    raw = SHIELDED.read_bytes()
    recs = importers.convert("auto", json.loads(raw), {"hazards": {"*": "HAZ-02"}}, "reports/field8.json", raw)
    assert len(recs) == 1
    r = recs[0]
    assert (r["kind"], r["id"]) == ("evidence", "haud-field8-random-shielded")
    f = r["fields"]
    assert validate_object("evidence", r["id"], f) == []
    assert f["type"] == "shield_report" and f["supports"] == ["hazard:HAZ-02"]
    assert f["environment"] == "haud/HazardGrid-v0" and f["recorded_on"] == "2026-12-24"
    assert (f["episodes"], f["interventions"], f["env_violations"], f["violations"]) == (10, 306, 0, 0)
    assert f["rules_checked"] == 17 and f["hazard_rules"] == {"hazard:HAZ-02": [f"R{i}" for i in range(1, 18)]}
    assert f["seeds"] == {"first": 1000, "last": 1009, "count": 10}
    assert len(f["sha256"]) == 64 and "unmapped_rules" not in f


def test_haud_rules_map_to_hazards_by_id_asp_or_source_and_unmapped_rules_are_listed():
    payload = load(SHIELDED)
    hazards = {"R1": "HAZ-01", ":- at((1,1)).": ["HAZ-01", "HAZ-02"], "R3": "other-project/hazard:HAZ-09"}
    f = importers.convert("haud", payload, {"hazards": hazards, "supports": ["requirement:REQ-03"]}, "r.json")[0]["fields"]
    assert f["hazard_rules"] == {"hazard:HAZ-01": ["R1", "R2"], "hazard:HAZ-02": ["R2"],
                                 "other-project/hazard:HAZ-09": ["R3"]}
    assert f["supports"] == ["hazard:HAZ-01", "hazard:HAZ-02", "other-project/hazard:HAZ-09", "requirement:REQ-03"]
    assert f["unmapped_rules"] == [f"R{i}" for i in range(4, 18)]
    with pytest.raises(EttleError, match="does not have: R99"):
        importers.convert("haud", payload, {"hazards": {"R99": "HAZ-01"}})


def test_haud_control_run_is_marked_and_supports_nothing_unless_told():
    f = importers.convert("haud", load(UNSHIELDED), {})[0]["fields"]
    assert f["rules_checked"] == 0 and f["env_violations"] == 409 and "supports" not in f
    assert "control" in f["notes"]


def test_not_a_haud_report():
    with pytest.raises(EttleError, match="haud/report-0.1"):
        importers.convert("haud", {"haud_report": "9"}, {})
    bad = load(SHIELDED)
    del bad["totals"]["env_violations"]
    with pytest.raises(EttleError, match="env_violations"):
        importers.convert("haud", bad, {})


def test_haud_report_satisfies_a_shield_gate_item(example, human, capsys):
    """The documented gate item: every mitigated high hazard has a shield report
    with zero environment violations. It fails before the import and passes after."""
    from ettle.cli import main
    from ettle.fold import fold
    from ettle.gates import GateFile, check_gate

    item = {"id": "shield-evidence", "say": "Every mitigated high hazard has a clean shield report",
            "each": {"kind": "hazard", "where": {"severity": ["high", "critical"], "status": "mitigated"}, "min": 1,
                     "has": {"kind": "evidence", "via": "supports",
                             "where": {"type": "shield_report", "env_violations": 0, "violations": 0}}}}
    gates = GateFile.model_validate({"phases": ["bench", "field"],
                                     "gates": [{"id": "g", "from": "bench", "to": "field", "requires": [item]}]})
    as_of = ops.parse_as_of("2027-03-01")

    def check():
        return check_gate(fold(example.store(SLUG).events()), gates, "g", as_of)

    assert not check()["passed"]  # the hand-entered report carries no counts
    example.policy_path().write_text(policy.DEFAULT_POLICY_YAML)

    def imp(path, opt):
        assert main(["import", SLUG, "--file", str(path), "--format", "haud", "--uri", f"reports/{path.name}",
                     "--opt", opt, "--root", str(example.root), "--json"]) == 0
        data = json.loads(capsys.readouterr().out)["data"]
        assert data["format"] == "haud"
        policy.approve(example, SLUG, data["proposal"]["id"], "lead", as_of)

    # A control run (no rules, 409 hazard entries) that names the hazards must not satisfy the gate.
    imp(UNSHIELDED, "supports=[hazard:HAZ-01, hazard:HAZ-02]")
    assert not check()["passed"]
    imp(SHIELDED, 'hazards={"*": [HAZ-01, HAZ-02]}')
    assert check()["passed"]


def test_haud_source_syncs(example):
    pdir = example.project_dir(SLUG)
    (pdir / "shield").mkdir()
    shutil.copy(SHIELDED, pdir / "shield")
    cfg = pdir / "project.yaml"
    cfg.write_text(cfg.read_text() + '  - {name: shield, type: haud, path: shield, hazards: {"*": HAZ-02}}\n')
    res = sync(Workspace(example.root), SLUG, "shield")
    assert res["sources"][0]["upserts"] == 1
    ev = ops.show(Workspace(example.root), SLUG, "evidence:haud-field8-random-shielded")["fields"]
    assert ev["supports"] == ["hazard:HAZ-02"] and ev["interventions"] == 306
    assert sync(Workspace(example.root), SLUG, dry_run=True)["would_write"] == 0
