"""MCP server over stdio (JSON-RPC 2.0, one message per line).

Read tools are always available. Write tools can only queue proposals for a
person to approve (see ettle.policy); they are not listed at all when the
server runs with ``--read-only`` or when policy.yaml switches proposals off.

Run it with ``ettle mcp`` from inside a workspace (or pass ``--root``).
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from typing import Any, TextIO

from ettle import __version__, ops, policy
from ettle.errors import EttleError
from ettle.workspace import Workspace

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = """\
ettle is the project and system-integration record of a robotics programme: for each project
(subsystems and the integration work that joins them) it holds requirements, interfaces
between subsystems, BOM parts, robots, calibrations, firmware, hazards, safety cases, test
runs, datasets, models and evidence, plus go/no-go gates between phases. Gates can span
projects ("the system field test needs every subsystem's bench gate to pass").
Use gate_check to answer "can we start <phase>?": it lists every missing item, in every
project it depends on. Use status for one project and programme_status for all of them.
Never claim a gate passes without gate_check.
To bring in facts you read with your own connectors (Jira, Drive, Confluence, GitHub, Slack),
map them to ettle kinds without inventing fields and call propose_batch with the source.
You cannot change the record: propose_* tools only queue a proposal that a person approves
with `ettle proposals approve`. Do not run that command yourself."""

_P = {"project": {"type": "string", "description": "Project slug, e.g. kerbside-pilot"}}
_ASOF = {"as_of": {"type": "string", "description": "YYYY-MM-DD; defaults to today or the project's frozen date"}}
_RO = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_PROPOSE = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


READ_TOOLS: list[dict[str, Any]] = [
    {"name": "projects", "description": "List projects with their current phase and next gates.",
     "inputSchema": _obj({}, [])},
    {"name": "status", "description": "Where a project is: phase, next gate and what it is missing, things needing attention (open high hazards, late parts, blocked issues, expired calibrations, failing tests), fleet firmware and calibration, procurement critical path.",
     "inputSchema": _obj({**_P, **_ASOF}, ["project"])},
    {"name": "gate_check", "description": "Check a go/no-go gate against recorded evidence and explain every missing item. Give gate, or to_phase (e.g. 'field' for 'can we start field testing?'), or neither for the gate(s) out of the current phase.",
     "inputSchema": _obj({**_P, "gate": {"type": "string"}, "to_phase": {"type": "string"}, **_ASOF}, ["project"])},
    {"name": "gates", "description": "List a project's phases and gate definitions.",
     "inputSchema": _obj(_P, ["project"])},
    {"name": "query", "description": "Find lifecycle objects of one kind, optionally filtered by field conditions (e.g. {\"severity\": \"high\", \"status\": \"open\"}).",
     "inputSchema": _obj({**_P, "kind": {"type": "string"}, "where": {"type": "object"},
                          "limit": {"type": "integer", "minimum": 1, "maximum": ops.MAX_LIMIT}}, ["project", "kind"])},
    {"name": "show", "description": "One object by reference (kind:id, e.g. hazard:HAZ-04) with its full event history and what references it.",
     "inputSchema": _obj({**_P, "ref": {"type": "string"}}, ["project", "ref"])},
    {"name": "log", "description": "Recent events of a project's append-only log.",
     "inputSchema": _obj({**_P, "kind": {"type": "string"}, "since": {"type": "string"},
                          "limit": {"type": "integer", "minimum": 1, "maximum": ops.MAX_LIMIT}}, ["project"])},
    {"name": "schema", "description": "JSON Schema of a lifecycle kind (or all kinds).",
     "inputSchema": _obj({"kind": {"type": "string"}}, [])},
    {"name": "proposals", "description": "List proposals and how they were resolved.",
     "inputSchema": _obj({**_P, "status": {"type": "string", "enum": ["open", "approved", "rejected"]}}, ["project"])},
    {"name": "programme_status", "description": "Every project at once: phase, next gate and what blocks it, high-priority attention, open proposals, gates that depend on other projects, and the interfaces between subsystems with their status.",
     "inputSchema": _obj({**_ASOF, "limit": {"type": "integer", "minimum": 1, "maximum": ops.MAX_LIMIT,
                                              "description": "most attention items to return (default 50)"}}, [])},
]

_SOURCE = {"type": "object", "description": "Where the records were read: {connector: e.g. jira, gdrive, confluence, github, slack; uri: the URL, query or id read; retrieved_at: ISO 8601 time}",
           "properties": {"connector": {"type": "string"}, "uri": {"type": "string"}, "retrieved_at": {"type": "string"},
                          "note": {"type": "string"}},
           "required": ["connector", "uri", "retrieved_at"], "additionalProperties": False}
_RECORDS = {"type": "array", "description": "Records in ettle's schema: {kind, id, fields, source_uri}. id comes from the source (issue key, part number, doc id); fields hold only what the source states; source_uri links the item itself.",
            "items": {"type": "object", "properties": {"kind": {"type": "string"}, "id": {"type": "string"},
                                                        "fields": {"type": "object"}, "source_uri": {"type": "string"}},
                      "required": ["kind", "id", "fields"], "additionalProperties": False}}
_DRY = {"dry_run": {"type": "boolean", "description": "validate and show what would be proposed, without queuing"}}

WRITE_TOOLS: list[dict[str, Any]] = [
    {"name": "propose_record", "description": "Propose recording or updating a lifecycle object (e.g. a test_run result with evidence links). Queues a proposal; a person must approve it. Does not change the record.",
     "inputSchema": _obj({**_P, "kind": {"type": "string"}, "id": {"type": "string"},
                          "fields": {"type": "object"}, "rationale": {"type": "string", "minLength": 1}},
                         ["project", "kind", "id", "fields", "rationale"])},
    {"name": "propose_gate_decision", "description": "Propose a go or no_go decision on a gate. A go is refused at approval if the gate does not pass.",
     "inputSchema": _obj({**_P, "gate": {"type": "string"}, "decision": {"type": "string", "enum": ["go", "no_go"]},
                          "rationale": {"type": "string", "minLength": 1}}, ["project", "gate", "decision", "rationale"])},
    {"name": "propose_waiver", "description": "Propose waiving one waivable gate item, with a reason and an expiry date.",
     "inputSchema": _obj({**_P, "gate": {"type": "string"}, "item": {"type": "string"},
                          "expires_on": {"type": "string"}, "rationale": {"type": "string", "minLength": 1}},
                         ["project", "gate", "item", "rationale"])},
    {"name": "propose_batch", "description": "Propose many records at once, read with your own connectors (Jira, Drive, Confluence, GitHub, Slack and so on) and mapped to ettle kinds. Every record is validated; the batch is queued as ONE proposal a person approves or rejects as a unit, and each record keeps its source. Records that match the record already are dropped, so re-proposing unchanged data queues nothing.",
     "inputSchema": _obj({**_P, "records": _RECORDS, "source": _SOURCE, "rationale": {"type": "string", "minLength": 1}, **_DRY},
                         ["project", "records", "source", "rationale"])},
    {"name": "propose_import", "description": "Propose the output of a Darg Labs tool as one batch: worldir (worldir.cell.v1 cell_requirements, worldir.dfm.v1 dfm_findings), graith (graith/0.1 evaluation receipts) or haud (haud/report-0.1 shield run reports). ettle converts it to requirements, test runs and evidence. options: worldir {id_prefix, priority, verification}; graith {id, requirements, stage, pass_if: {metric: {lte|gte: n}}}; haud {id, hazards: {rule id, ASP or source text, or \"*\": hazard id(s)}, supports}.",
     "inputSchema": _obj({**_P, "format": {"type": "string", "enum": ["worldir", "graith", "haud"]}, "payload": {"type": "object"},
                          "uri": {"type": "string", "description": "where this output is kept or was read from"},
                          "retrieved_at": {"type": "string"}, "options": {"type": "object"},
                          "rationale": {"type": "string", "minLength": 1}, **_DRY},
                         ["project", "format", "payload", "uri", "rationale"])},
]
for t in READ_TOOLS:
    t["annotations"] = _RO
for t in WRITE_TOOLS:
    t["annotations"] = _PROPOSE


def _check_args(schema: dict, args: dict) -> None:
    """Minimal contract check: required keys, no unknown keys, basic types."""
    if not isinstance(args, dict):
        raise EttleError("invalid_args", "arguments must be an object")
    props = schema.get("properties", {})
    missing = [k for k in schema.get("required", []) if k not in args]
    if missing:
        raise EttleError("invalid_args", f"missing arguments: {', '.join(missing)}")
    extra = [k for k in args if k not in props]
    if extra:
        raise EttleError("invalid_args", f"unknown arguments: {', '.join(extra)}")
    types = {"string": str, "object": dict, "integer": int, "array": list, "boolean": bool}
    for k, v in args.items():
        want = types.get(props[k].get("type"))
        if want and not isinstance(v, want):
            raise EttleError("invalid_args", f"{k} must be a {props[k]['type']}")
        if "enum" in props[k] and v not in props[k]["enum"]:
            raise EttleError("invalid_args", f"{k} must be one of {props[k]['enum']}")


class Server:
    def __init__(self, root: str | None = None, read_only: bool = False):
        self.root = root
        self.read_only = read_only
        self.client = "agent"

    def ws(self) -> Workspace:
        return Workspace.find(self.root)

    def writes_enabled(self) -> bool:
        if self.read_only:
            return False
        try:
            return policy.load_policy(self.ws()).agents.proposals
        except EttleError:
            return False

    def tools(self) -> list[dict]:
        return READ_TOOLS + (WRITE_TOOLS if self.writes_enabled() else [])

    def call(self, name: str, args: dict) -> Any:
        tool = next((t for t in self.tools() if t["name"] == name), None)
        if tool is None:
            raise EttleError("not_found", f"no tool {name!r}" + (" (write tools are off)" if name.startswith("propose_") else ""))
        _check_args(tool["inputSchema"], args)
        ws = self.ws()
        a = dict(args)
        handlers: dict[str, Callable[[], Any]] = {
            "projects": lambda: ops.projects(ws),
            "status": lambda: ops.status(ws, a["project"], a.get("as_of")),
            "gate_check": lambda: ops.gate_check(ws, a["project"], a.get("gate"), a.get("to_phase"), a.get("as_of")),
            "gates": lambda: ops.gate_list(ws, a["project"]),
            "query": lambda: ops.query(ws, a["project"], a["kind"], a.get("where"), a.get("limit", 100)),
            "show": lambda: ops.show(ws, a["project"], a["ref"]),
            "log": lambda: ops.log(ws, a["project"], a.get("limit", 50), a.get("kind"), a.get("since")),
            "schema": lambda: ops.schema(a.get("kind")),
            "proposals": lambda: {"proposals": [p.model_dump() for p in policy.list_proposals(ws, a["project"], a.get("status"))]},
            "propose_record": lambda: policy.propose(ws, a["project"], "record",
                                                     {"kind": a["kind"], "id": a["id"], "fields": a["fields"]},
                                                     a["rationale"], self.proposer()),
            "propose_gate_decision": lambda: policy.propose(ws, a["project"], "gate_decision",
                                                            {"gate": a["gate"], "decision": a["decision"]},
                                                            a["rationale"], self.proposer()),
            "propose_waiver": lambda: policy.propose(ws, a["project"], "waiver",
                                                     {"gate": a["gate"], "item": a["item"], "expires_on": a.get("expires_on")},
                                                     a["rationale"], self.proposer()),
            "programme_status": lambda: ops.programme_status(ws, a.get("as_of"), a.get("limit", 50)),
            "propose_batch": lambda: ops.import_batch(ws, a["project"], a["records"], a["source"], a["rationale"],
                                                      self.proposer(), dry_run=bool(a.get("dry_run"))),
            "propose_import": lambda: self._propose_import(ws, a),
        }
        return handlers[name]()

    def _propose_import(self, ws: Workspace, a: dict) -> Any:
        from ettle.model import utcnow

        ws.project_dir(a["project"])
        records = ops.tool_records(a["format"], a["payload"], a.get("options"), a["uri"])
        source = {"connector": a["format"], "uri": a["uri"], "retrieved_at": a.get("retrieved_at") or utcnow().isoformat()}
        return ops.import_batch(ws, a["project"], records, source, a["rationale"], self.proposer(),
                                dry_run=bool(a.get("dry_run")), tool="propose_import")

    def proposer(self) -> str:
        return f"agent:{self.client}"

    def handle(self, msg: dict) -> dict | None:
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if mid is None:  # notification
            return None
        try:
            if method == "initialize":
                info = params.get("clientInfo") or {}
                self.client = "".join(c for c in str(info.get("name") or "agent") if c.isalnum() or c in "-_.")[:40] or "agent"
                want = params.get("protocolVersion")
                ver = want if want in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
                result = {
                    "protocolVersion": ver,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "ettle", "version": __version__},
                    "instructions": INSTRUCTIONS,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools()}
            elif method == "tools/call":
                try:
                    data = self.call(params.get("name", ""), params.get("arguments") or {})
                    text = json.dumps(data, indent=1, sort_keys=True, default=str)
                    result = {"content": [{"type": "text", "text": text}], "structuredContent": json.loads(text) if isinstance(data, dict) else {"result": data}, "isError": False}
                except EttleError as e:
                    result = {"content": [{"type": "text", "text": json.dumps({"error": e.to_dict()}, indent=1)}], "isError": True}
            elif method in ("resources/list", "prompts/list"):
                result = {method.split("/")[0]: []}
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
        except Exception as e:  # noqa: BLE001 - never crash the server on one bad call
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(root: str | None = None, read_only: bool = False, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    srv = Server(root, read_only)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            resp: dict | None = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            resp = srv.handle(msg) if isinstance(msg, dict) else {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        if resp is not None:
            stdout.write(json.dumps(resp) + "\n")
            stdout.flush()
