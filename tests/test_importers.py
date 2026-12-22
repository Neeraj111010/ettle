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
