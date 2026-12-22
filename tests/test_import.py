"""Batch imports: records an agent read with its own connectors, proposed as one unit."""

import json

import pytest

from ettle import ops, policy
from ettle.cli import main
from ettle.errors import EttleError
from ettle.mcp import Server

from . import recipes
from .conftest import REPO, SLUG

FIX = REPO / "tests" / "fixtures" / "agent_connectors"
WHEN = "2027-02-14T09:00:00Z"
BASE = "https://example.atlassian.net"


def load(name):
    return json.loads((FIX / name).read_text())


@pytest.fixture
def ws(example):
    """The example workspace with the default policy, which lets agents import issues and parts."""
    example.policy_path().write_text(policy.DEFAULT_POLICY_YAML)
    return example


def jira_batch():
    return recipes.jira(load("jira_search.json"), WHEN, BASE)


def propose(ws, batch, **kw):
    return ops.import_batch(ws, SLUG, batch["records"], batch["source"], "Jira ARM project", "agent:a", **kw)


def test_a_batch_is_one_proposal_that_changes_nothing_until_approved(ws, human):
    before = ops.query(ws, SLUG, "issue")["total"]
    r = propose(ws, jira_batch())
    assert r["queued"] and len(r["proposal"]["payload"]["records"]) == 4
    assert ops.query(ws, SLUG, "issue")["total"] == before
    out = policy.approve(ws, SLUG, r["proposal"]["id"], "lead", ops.parse_as_of("2027-03-01"))
    assert len(out["event_ids"]) == 4
    assert ops.show(ws, SLUG, "hazard:ARM-7")["fields"]["severity"] == "high"
    assert ops.show(ws, SLUG, "issue:ARM-15")["fields"]["blocked"] is True
    assert policy.verify_audit(ws, SLUG)["ok"]


def test_reproposing_unchanged_data_does_nothing(ws, human):
    first = propose(ws, jira_batch())
    again = propose(ws, {**jira_batch(), "source": {**jira_batch()["source"], "retrieved_at": "2027-02-15T09:00:00Z"}})
    assert again["duplicate"] and again["proposal"]["id"] == first["proposal"]["id"]  # still open: same proposal
    policy.approve(ws, SLUG, first["proposal"]["id"], "lead", ops.parse_as_of("2027-03-01"))
    audit_n = len(ws.store(SLUG).read("audit"))
    props_n = len(ws.store(SLUG).read("proposals"))
    after = propose(ws, jira_batch())
    assert after["proposal"] is None and after["unchanged"] == 4 and not after["queued"]
    assert len(ws.store(SLUG).read("audit")) == audit_n and len(ws.store(SLUG).read("proposals")) == props_n


def test_only_changed_records_are_proposed(ws, human):
    pid = propose(ws, jira_batch())["proposal"]["id"]
    policy.approve(ws, SLUG, pid, "lead", ops.parse_as_of("2027-03-01"))
    search = load("jira_search.json")
    search["issues"][2]["fields"]["labels"] = ["perception"]  # ARM-15 no longer blocked
    r = propose(ws, recipes.jira(search, "2027-02-20T09:00:00Z", BASE))
    recs = r["proposal"]["payload"]["records"]
    assert r["unchanged"] == 3 and [x["id"] for x in recs] == ["ARM-15"]
    assert recs[0]["fields"] == {"labels": ["perception"], "blocked": False}


def test_a_persons_correction_survives_a_reimport(ws, human, monkeypatch):
    pid = propose(ws, jira_batch())["proposal"]["id"]
    policy.approve(ws, SLUG, pid, "lead", ops.parse_as_of("2027-03-01"))
    monkeypatch.setenv("ETTLE_NOW", "2027-03-01T13:00:00Z")
    ops.record(ws, SLUG, "hazard", "ARM-7", {"status": "mitigated"}, "safety-lead")
    r = propose(ws, jira_batch())
    assert r["proposal"] is None and ops.show(ws, SLUG, "hazard:ARM-7")["fields"]["status"] == "mitigated"


def test_invented_values_are_refused_all_at_once(ws):
    b = jira_batch()
    b["records"][1]["fields"]["status"] = "Approved"  # copied as is, not mapped
    b["records"][2]["fields"]["state"] = "In Progress"
    n = len(ws.store(SLUG).read("proposals"))
    with pytest.raises(EttleError) as e:
        propose(ws, b)
    assert e.value.code == "validation_error"
    assert set(e.value.details["problems"]) == {"requirement:ARM-12", "issue:ARM-15"}
    assert len(ws.store(SLUG).read("proposals")) == n
    assert ws.store(SLUG).read("audit")[-1]["decision"] == "denied"


@pytest.mark.parametrize("source, msg", [
    ({"connector": "jira", "uri": "x"}, "retrieved_at"),
    ({"connector": "jira", "retrieved_at": WHEN}, "uri"),
    ({"connector": "", "uri": "x", "retrieved_at": WHEN}, "connector"),
    ({"connector": "jira", "uri": "x", "retrieved_at": "yesterday"}, "retrieved_at"),
    ({"connector": "jira", "uri": "x", "retrieved_at": WHEN, "by": "me"}, "unknown source keys"),
])
def test_the_source_must_be_cited(ws, source, msg):
    with pytest.raises(EttleError) as e:
        ops.import_batch(ws, SLUG, jira_batch()["records"], source, "r", "agent:a")
    assert msg in e.value.message


def test_record_shape_is_checked(ws):
    for bad in ([], [{"kind": "issue", "id": "X", "fields": {}, "extra": 1}], [{"kind": "issue", "fields": {}}],
                [{"kind": "issue", "id": "X", "fields": {}}, {"kind": "issue", "id": "X", "fields": {}}]):
        with pytest.raises(EttleError):
            ops.import_batch(ws, SLUG, bad, jira_batch()["source"], "r", "agent:a")


def test_policy_governs_batches(ws):
    b = jira_batch()
    ws.policy_path().write_text("version: 1\nagents: {kinds: [requirement]}\n")
    with pytest.raises(EttleError) as e:
        propose(ws, b)
    assert e.value.code == "policy_denied" and "hazard, issue" in e.value.message
    ws.policy_path().write_text("version: 1\nagents: {batches: false}\n")
    with pytest.raises(EttleError):
        propose(ws, b)
    ws.policy_path().write_text("version: 1\nagents: {max_batch_records: 2}\n")
    with pytest.raises(EttleError) as e:
        propose(ws, b)
    assert "limit is 2" in e.value.message


def test_dry_run_queues_and_audits_nothing(ws):
    n = (len(ws.store(SLUG).read("proposals")), len(ws.store(SLUG).read("audit")))
    r = propose(ws, jira_batch(), dry_run=True)
    assert r["dry_run"] and len(r["would_propose"]["records"]) == 4
    assert (len(ws.store(SLUG).read("proposals")), len(ws.store(SLUG).read("audit"))) == n


def test_provenance_shows_in_show_log_and_audit(ws, human):
    pid = propose(ws, jira_batch())["proposal"]["id"]
    policy.approve(ws, SLUG, pid, "lead", ops.parse_as_of("2027-03-01"))
    shown = ops.show(ws, SLUG, "issue:ARM-15")
    prov = shown["provenance"][0]
    assert prov["connector"] == "jira" and prov["retrieved_at"] == WHEN and prov["proposal"] == pid
    assert prov["record_uri"] == f"{BASE}/browse/ARM-15"
    assert shown["history"][-1]["provenance"]["uri"].startswith(BASE)
    logged = [e for e in ops.log(ws, SLUG)["events"] if e["object_id"] == "ARM-15"]
    assert logged[-1]["provenance"]["connector"] == "jira" and logged[-1]["source_key"] == "import:jira"
    audit = ws.store(SLUG).read("audit")
    assert audit[-2]["decision"] == "proposed" and audit[-2]["source"]["connector"] == "jira" and audit[-2]["records"] == 4
    assert audit[-1]["decision"] == "approved" and audit[-1]["source"]["retrieved_at"] == WHEN


def test_approval_rechecks_the_records(ws, human):
    pid = propose(ws, jira_batch())["proposal"]["id"]
    ops.record(ws, SLUG, "hazard", "ARM-7", {"likelihood": "often"}, "lead")  # makes the object invalid
    with pytest.raises(EttleError) as e:
        policy.approve(ws, SLUG, pid, "lead", ops.parse_as_of("2027-03-01"))
    assert e.value.code == "conflict"


@pytest.mark.parametrize("name, build", [
    ("github", lambda: recipes.github(load("github_issues.json"), "example-org/arm-cell", WHEN)),
    ("gdrive", lambda: recipes.gdrive_requirements({**load("gdrive_doc.json"), "_retrieved_at": WHEN})),
    ("confluence", lambda: recipes.confluence_interfaces(load("confluence_page.json"), WHEN)),
    ("sheets", lambda: recipes.sheet_bom(load("sheets_bom.json"), WHEN)),
    ("slack", lambda: recipes.chat_decision(load("slack_thread.json"), WHEN, 0, {"ARM-7": "hazard"})),
])
def test_every_recipe_gives_records_ettle_accepts(ws, human, name, build):
    batch = build()
    r = ops.import_batch(ws, SLUG, batch["records"], batch["source"], f"{name} recipe", "agent:a")
    assert r["queued"], r
    policy.approve(ws, SLUG, r["proposal"]["id"], "lead", ops.parse_as_of("2027-03-01"))
    for rec in batch["records"]:
        o = ops.show(ws, SLUG, f"{rec['kind']}:{rec['id']}")
        assert o["provenance"][0]["connector"] == batch["source"]["connector"]
    assert not [p for p in ops.status(ws, SLUG)["problems"] if p["problem"] == "invalid"]


def test_slack_recipe_links_only_what_the_thread_names(ws):
    rec = recipes.chat_decision(load("slack_thread.json"), WHEN, 0, {"ARM-7": "hazard", "ARM-99": "issue"})["records"][0]
    assert rec["fields"]["supports"] == ["hazard:ARM-7"] and rec["fields"]["type"] == "decision"


# --------------------------------------------------------------------------- CLI and MCP


def run(capsys, *args):
    code = main(list(args))
    return code, capsys.readouterr().out


def test_cli_import_jsonl(ws, tmp_path, capsys):
    b = jira_batch()
    f = tmp_path / "records.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in [{"source": b["source"]}, *b["records"]]) + "\n")
    root = str(ws.root)
    code, out = run(capsys, "import", SLUG, "--file", str(f), "--dry-run", "--root", root, "--json")
    assert code == 0 and len(json.loads(out)["data"]["would_propose"]["records"]) == 4
    code, out = run(capsys, "import", SLUG, "--file", str(f), "--root", root, "--json")
    data = json.loads(out)["data"]
    assert code == 0 and data["queued"] and data["proposal"]["proposed_by"] == "import:jira"
    pid = data["proposal"]["id"]
    code, out = run(capsys, "proposals", "show", SLUG, pid, "--root", root)
    assert code == 0 and "issue:ARM-15" in out and "read from jira" in out
    code, out = run(capsys, "proposals", "list", SLUG, "--root", root)
    assert "batch(4)" in out


def test_cli_import_json_and_flags(ws, tmp_path, capsys):
    b = jira_batch()
    f = tmp_path / "records.json"
    f.write_text(json.dumps({"records": b["records"]}))
    code, out = run(capsys, "import", SLUG, "--file", str(f), "--root", str(ws.root), "--json")
    assert code == 2 and "connector" in json.loads(out)["error"]["message"]
    code, out = run(capsys, "import", SLUG, "--file", str(f), "--connector", "jira", "--uri", "ARM", "--retrieved-at", WHEN,
                    "--by", "ops-lead", "--root", str(ws.root), "--json")
    assert code == 0 and json.loads(out)["data"]["proposal"]["payload"]["source"]["uri"] == "ARM"


def test_mcp_propose_batch(ws):
    srv = Server(str(ws.root))
    names = [t["name"] for t in srv.tools()]
    assert {"propose_batch", "propose_import", "programme_status"} <= set(names)
    b = jira_batch()
    args = {"project": SLUG, "records": b["records"], "source": b["source"], "rationale": "Jira ARM"}
    res = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "propose_batch", "arguments": args}})["result"]
    assert not res["isError"] and res["structuredContent"]["proposal"]["proposed_by"] == "agent:agent"
    bad = {**args, "records": "not a list"}
    res = srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "propose_batch", "arguments": bad}})["result"]
    assert res["isError"]
    ro = Server(str(ws.root), read_only=True)
    assert "propose_batch" not in [t["name"] for t in ro.tools()] and "programme_status" in [t["name"] for t in ro.tools()]
