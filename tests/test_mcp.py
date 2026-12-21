import json
import subprocess
import sys

from ettle.mcp import Server

from .conftest import SLUG


def call(srv, name, args, i=2):
    r = srv.handle({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return r["result"]


def test_initialize_and_list(example):
    srv = Server(str(example.root))
    init = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "claude-code"}, "capabilities": {}}})
    assert init["result"]["protocolVersion"] == "2025-06-18"
    names = [t["name"] for t in srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
    assert "gate_check" in names and "propose_record" in names
    assert srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_read_only_hides_write_tools(example):
    srv = Server(str(example.root), read_only=True)
    names = [t["name"] for t in srv.tools()]
    assert not any(n.startswith("propose_") for n in names)
    assert call(srv, "propose_record", {})["isError"]


def test_can_we_start_field_testing(example):
    res = call(Server(str(example.root)), "gate_check", {"project": SLUG, "to_phase": "field"})
    data = res["structuredContent"]
    assert res["isError"] is False and data["passed"] is False
    assert "imu-calibrated" in data["results"][0]["blocking"]


def test_contract_violations_are_errors_not_crashes(example):
    srv = Server(str(example.root))
    assert call(srv, "gate_check", {"project": SLUG, "bogus": 1})["isError"]
    assert call(srv, "query", {"project": SLUG})["isError"]
    assert call(srv, "show", {"project": SLUG, "ref": "hazard:NOPE"})["isError"]


def test_proposal_is_attributed_to_the_client(example):
    srv = Server(str(example.root))
    srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "codex"}}})
    res = call(srv, "propose_record", {"project": SLUG, "kind": "evidence", "id": "EV-9", "fields": {"type": "report"}, "rationale": "r"})
    assert res["structuredContent"]["proposal"]["proposed_by"] == "agent:codex"


def test_stdio_round_trip(example):
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "status", "arguments": {"project": SLUG}}},
        {"jsonrpc": "2.0", "id": 3, "method": "nope"},
    ]
    p = subprocess.run([sys.executable, "-m", "ettle", "mcp", "--root", str(example.root)],
                       input="\n".join(json.dumps(m) for m in msgs) + "\nnot json\n",
                       capture_output=True, text=True, timeout=60)
    out = [json.loads(line) for line in p.stdout.splitlines()]
    assert [o.get("id") for o in out] == [1, 2, 3, None]
    assert json.loads(out[1]["result"]["content"][0]["text"])["phase"] == "bench"
    assert out[2]["error"]["code"] == -32601 and out[3]["error"]["code"] == -32700
