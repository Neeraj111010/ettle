import pytest

from ettle import ops, policy
from ettle.errors import EttleError

from .conftest import SLUG

REC = {"kind": "test_run", "id": "SIM-020", "fields": {"evidence": ["reports/sim-020-rerun.html"]}}


def test_agent_proposal_changes_nothing_until_a_person_approves(example, human):
    before = ops.show(example, SLUG, "test_run:SIM-020")["fields"].get("evidence")
    r = policy.propose(example, SLUG, "record", REC, "report was never linked", "agent:a")
    pid = r["proposal"]["id"]
    assert ops.show(example, SLUG, "test_run:SIM-020")["fields"].get("evidence") == before
    with pytest.raises(EttleError) as e:
        policy.approve(example, SLUG, pid, "agent:a", ops.parse_as_of("2027-03-01"))
    assert e.value.code == "policy_denied"
    out = policy.approve(example, SLUG, pid, "perception-lead", ops.parse_as_of("2027-03-01"))
    assert out["status"] == "approved"
    assert ops.show(example, SLUG, "test_run:SIM-020")["fields"]["evidence"] == ["reports/sim-020-rerun.html"]
    assert policy.verify_audit(example, SLUG)["ok"]


def test_duplicate_proposal_is_not_queued_twice(example):
    a = policy.propose(example, SLUG, "record", REC, "x", "agent:a")
    b = policy.propose(example, SLUG, "record", REC, "x again", "agent:a")
    assert b["duplicate"] and a["proposal"]["id"] == b["proposal"]["id"]


def test_policy_denials_are_audited(example):
    n = policy.verify_audit(example, SLUG)["records"]
    with pytest.raises(EttleError) as e:
        policy.propose(example, SLUG, "record", {"kind": "safety_case", "id": "SC-01", "fields": {"status": "approved"}}, "x", "agent:a")
    assert e.value.code == "policy_denied"
    with pytest.raises(EttleError):
        policy.propose(example, SLUG, "waiver", {"gate": "field-test", "item": "sim-evidence"}, "x", "agent:a")
    audit = example.store(SLUG).read("audit")
    assert len(audit) == n + 2 and all(r["decision"] == "denied" for r in audit[-2:])


def test_invalid_records_are_refused(example):
    with pytest.raises(EttleError) as e:
        policy.propose(example, SLUG, "record", {"kind": "test_run", "id": "X", "fields": {"result": "maybe"}}, "x", "agent:a")
    assert e.value.code == "validation_error"


def test_kill_switch(example):
    example.policy_path().write_text("version: 1\nagents: {proposals: false}\n")
    with pytest.raises(EttleError):
        policy.propose(example, SLUG, "record", REC, "x", "agent:a")


def test_approval_needs_a_terminal(example, monkeypatch):
    monkeypatch.delenv("ETTLE_APPROVE_NONINTERACTIVE", raising=False)
    pid = policy.propose(example, SLUG, "record", REC, "x", "agent:a")["proposal"]["id"]
    with pytest.raises(EttleError) as e:
        policy.approve(example, SLUG, pid, "lead", ops.parse_as_of("2027-03-01"))
    assert "interactive" in e.value.message


def test_gate_go_proposal_is_rechecked_at_approval(example, human):
    pid = policy.propose(example, SLUG, "gate_decision", {"gate": "field-test", "decision": "go"}, "looks done", "agent:a")["proposal"]["id"]
    with pytest.raises(EttleError) as e:
        policy.approve(example, SLUG, pid, "lead", ops.parse_as_of("2027-03-01"))
    assert e.value.code == "conflict"


def test_reject(example, human):
    pid = policy.propose(example, SLUG, "record", REC, "x", "agent:a")["proposal"]["id"]
    policy.reject(example, SLUG, pid, "lead", "wrong report")
    assert [p.status for p in policy.list_proposals(example, SLUG) if p.id == pid] == ["rejected"]


def test_tampered_audit_is_detected(example):
    p = example.project_dir(SLUG) / "audit.jsonl"
    p.write_text(p.read_text().replace("denied", "allowed", 1))
    assert not policy.verify_audit(example, SLUG)["ok"]
