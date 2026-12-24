from ettle import ops
from ettle.connectors.github import GitHubConnector, _decode_stream
from ettle.connectors.tables import BomConnector
from ettle.sync import sync

from .conftest import SLUG


def test_resync_of_example_is_a_no_op(example):
    r = sync(example, SLUG)
    assert r["written"] == 0
    assert all(s["upserts"] == 0 and s["retired"] == 0 for s in r["sources"])


def test_changed_row_becomes_one_upsert_with_only_the_change(example):
    p = example.project_dir(SLUG) / "calibrations.csv"
    p.write_text(p.read_text().replace("CAL-105,kp-03,imu,2026-11-14,2027-02-14", "CAL-105,kp-03,imu,2027-02-28,2027-05-28"))
    r = sync(example, SLUG)
    assert r["written"] == 1
    ev = ops.log(example, SLUG, limit=1)["events"][0]
    assert ev["object_id"] == "CAL-105" and set(ev["data"]) == {"performed_on", "valid_until"}
    assert ops.gate_check(example, SLUG, "field-test")["results"][0]["items"][2]["passed"]


def test_removed_row_is_retired_and_a_person_wins_over_an_unchanged_source(example):
    ops.record(example, SLUG, "hazard", "HAZ-04", {"status": "mitigated"}, "safety-lead")
    p = example.project_dir(SLUG) / "robots.csv"
    p.write_text("\n".join(ln for ln in p.read_text().splitlines() if not ln.startswith("kp-03")) + "\n")
    r = sync(example, SLUG)
    assert {s["name"]: s["retired"] for s in r["sources"]}["robots"] == 1
    assert ops.query(example, SLUG, "robot")["total"] == 2
    haz = ops.show(example, SLUG, "hazard:HAZ-04")
    assert haz["fields"]["status"] == "mitigated"  # docs unchanged, so the person's update stands


def test_bom_headers_weeks_and_status(tmp_path):
    (tmp_path / "bom.csv").write_text(
        "MPN,Desc,Quantity,Vendor,Lead time (weeks),Order status,Need by,Long lead\n"
        "X-1,Widget,4,Acme,3,PO placed,2027-01-01,Y\n"
        "X-2,Gadget,1,Acme,,To order,,\n"
    )
    recs = BomConnector("bom", {"path": "bom.csv"}, tmp_path).run().records
    a, b = recs
    assert a.object_id == "X-1" and a.data["lead_time_days"] == 21 and a.data["qty"] == 4
    assert a.data["status"] == "ordered" and a.data["critical"] is True and a.data["supplier"] == "Acme"
    assert b.data["status"] == "not_ordered"


def test_github_normalises_issues_labels_and_refs(example):
    c = GitHubConnector("t", {"repo": "o/r", "kind_labels": {"hazard": "hazard"}}, example.project_dir(SLUG))
    recs = c.normalize([
        {"number": 7, "title": "Slip on ramp", "body": "see robot:kp-02", "state": "open",
         "labels": [{"name": "hazard"}, {"name": "severity:medium"}, {"name": "blocked"}],
         "html_url": "u", "updated_at": "2027-01-01T00:00:00Z"},
    ])
    issue, hazard = recs
    assert issue.object_id == "o/r#7" and issue.data["blocked"] and issue.data["refs"] == ["robot:kp-02"]
    assert hazard.kind == "hazard" and hazard.object_id == "GH-7"
    assert hazard.data["severity"] == "medium" and hazard.data["status"] == "open"


def test_gh_paginated_output_is_decoded():
    assert [x["n"] for x in _decode_stream('[{"n":1}]\n[{"n":2},{"n":3}]')] == [1, 2, 3]


def test_github_uses_gh_api_get_only(example, monkeypatch):
    calls = []
    c = GitHubConnector("t", {"repo": "o/r"}, example.project_dir(SLUG))
    monkeypatch.setattr(c, "runner", lambda args: calls.append(args) or "[]")
    c.fetch("2027-01-01T00:00:00Z")
    assert calls[0][:3] == ["api", "--method", "GET"] and "since=2027-01-01T00:00:00Z" in calls[0][-1]


def test_docs_table_front_matter_and_refs(example):
    docs = {o["id"]: o for o in ops.query(example, SLUG, "document")["objects"]}
    assert "hazard:HAZ-04" in docs["docs/safety-case.md"]["fields"]["refs"]
    req = ops.show(example, SLUG, "requirement:REQ-03")
    assert req["fields"]["verification"] == ["sim", "bench", "field"]
    assert "test_run:BEN-032" in req["referenced_by"]


def test_csv_unmapped_id_is_reported_without_changing_raw_data(tmp_path):
    from ettle.connectors.tables import CsvConnector

    raw = {"path": "parts.csv", "text": "Code,Other,Name\nP1,,motor\n,P2,sensor\n"}
    connector = CsvConnector("parts", {"kind": "part", "columns": {"Code": "id"}}, tmp_path)
    records, warnings = connector.normalize_with_warnings(raw)
    assert [r.object_id for r in records] == ["P1"]
    assert warnings == ['parts.csv:3: no value in id column "id"']
    assert connector.normalize(raw) == records
    assert connector.normalize_with_warnings(raw) == (records, warnings)
