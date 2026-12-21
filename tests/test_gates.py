from datetime import date

import pytest
from pydantic import ValidationError

from ettle import ops, policy
from ettle.errors import EttleError
from ettle.fold import fold
from ettle.gates import GateFile, check_gate, current_phase, load_gates

from .conftest import SLUG

AS_OF = date(2027, 3, 1)


def field(ws):
    return ops.gate_check(ws, SLUG, "field-test")["results"][0]


def test_example_is_in_bench_with_field_test_next(example):
    s = ops.status(example, SLUG)
    assert s["phase"] == "bench"
    assert [g["gate"] for g in s["next_gates"]] == ["field-test"]


def test_field_test_explains_every_missing_item(example):
    r = field(example)
    assert not r["passed"]
    assert r["blocking"] == [
        "safety-case-approved", "no-open-high-hazards", "imu-calibrated", "bench-evidence", "sim-evidence",
    ]
    assert r["advisory_failing"] == ["one-firmware"]
    items = {i["id"]: i for i in r["items"]}
    assert items["no-open-high-hazards"]["missing"][0]["ref"] == "hazard:HAZ-04"
    imu = items["imu-calibrated"]["missing"][0]
    assert imu["ref"] == "robot:kp-03"
    assert imu["near_misses"][0]["ref"] == "calibration:CAL-105"
    assert "2027-02-14" in imu["near_misses"][0]["why_not"][0]
    assert items["sim-evidence"]["missing"][0]["near_misses"][0]["why_not"] == ["evidence is empty"]
    assert items["safety-case-approved"]["near_misses"][0]["ref"] == "safety_case:SC-01"


def test_to_phase_finds_the_gate(example):
    r = ops.gate_check(example, SLUG, to_phase="field")
    assert [x["gate"] for x in r["results"]] == ["field-test"]


def fix_everything(ws):
    by = "test-lead"
    ops.record(ws, SLUG, "safety_case", "SC-01", {"status": "approved", "approved_by": "safety-board"}, by)
    ops.record(ws, SLUG, "hazard", "HAZ-04", {"status": "mitigated"}, by)
    ops.record(ws, SLUG, "calibration", "CAL-107", {"robot": "kp-03", "type": "imu", "result": "pass",
                                                     "performed_on": "2027-02-28", "valid_until": "2027-05-28"}, by)
    ops.record(ws, SLUG, "test_run", "BEN-036", {"stage": "bench", "requirements": ["REQ-03"], "robot": "kp-01",
                                                  "result": "pass", "evidence": ["logs/ben-036.mcap"]}, by)
    ops.record(ws, SLUG, "test_run", "SIM-020", {"evidence": ["reports/sim-020.html"]}, by)


def test_gate_passes_once_evidence_is_recorded(example):
    fix_everything(example)
    r = field(example)
    assert r["passed"], r["blocking"]
    assert r["advisory_failing"] == ["one-firmware"]  # advisory never blocks


def test_go_is_refused_on_a_failing_gate(example):
    with pytest.raises(EttleError) as e:
        policy.decision_event(example, SLUG, "field-test", "go", "lead", None, AS_OF)
    assert e.value.code == "conflict"
    assert "imu-calibrated" in e.value.details["blocking"]


def test_go_moves_the_phase(example):
    fix_everything(example)
    ev = policy.decision_event(example, SLUG, "field-test", "go", "lead", "ok", AS_OF)
    example.store(SLUG).append_events([ev])
    assert ops.status(example, SLUG)["phase"] == "field"


def test_waiver_counts_only_for_waivable_items(example):
    ops.record(example, SLUG, "waiver", "field-test/camera-calibrated", {"gate": "field-test", "item": "camera-calibrated", "reason": "x", "by": "lead"}, "lead")
    ops.record(example, SLUG, "waiver", "field-test/imu-calibrated", {"gate": "field-test", "item": "imu-calibrated", "reason": "x", "by": "lead"}, "lead")
    items = {i["id"]: i for i in field(example)["items"]}
    assert "waived" not in items["imu-calibrated"]
    assert items["imu-calibrated"]["waiver_ignored"]


def test_waiver_expires(example):
    ops.record(example, SLUG, "test_run", "SIM-020", {"evidence": []}, "x")
    ops.record(example, SLUG, "waiver", "field-test/sim-evidence",
               {"gate": "field-test", "item": "sim-evidence", "reason": "report pending", "by": "lead", "expires_on": "2027-03-10"}, "lead")
    assert "sim-evidence" in field(example)["waived"]
    r = ops.gate_check(example, SLUG, "field-test", as_of="2027-03-11")["results"][0]
    assert "sim-evidence" in r["blocking"]


def test_stale_go_is_flagged(example):
    s = ops.status(example, SLUG)
    bench = [d for d in s["decisions"] if d["gate"] == "bench-start"][-1]
    assert bench["stale"] is True
    assert bench["now_blocking"] == ["sim-evidence"]


def test_gate_file_validation():
    with pytest.raises(ValidationError):
        GateFile.model_validate({"phases": ["a"], "gates": [{"id": "g", "from": "a", "to": "b", "requires": []}]})
    with pytest.raises(ValidationError):
        GateFile.model_validate({"phases": ["a", "b"], "gates": [{"id": "g", "from": "a", "to": "b", "requires": [
            {"id": "x", "say": "two checks", "exists": {"kind": "hazard"}, "none": {"kind": "hazard"}}]}]})


def test_uniform_and_all_checks(example):
    st = fold(example.store(SLUG).events())
    gates = load_gates(example.project_dir(SLUG) / "gates.yaml")
    assert current_phase(gates, "requirements", st) == "bench"
    r = check_gate(st, gates, "build-start", AS_OF)
    assert r["passed"]
