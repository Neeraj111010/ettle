"""The policy layer between agents and the project record.

Agents never write lifecycle facts directly. An agent's write tool can only
*propose*; a person approves or rejects each proposal with the CLI. There is no
automatic tier and no setting that adds one.

Layers, in order, for every agent write:

1. **Contract.** Arguments are validated against the tool's JSON Schema and the
   lifecycle kind's schema. Malformed calls are refused.
2. **Policy.** ``policy.yaml`` decides whether agents may propose at all (a kill
   switch), for which projects, which kinds, gate decisions and waivers, and how
   many proposals may be open at once.
3. **Queue.** An allowed call becomes a proposal with a content-derived id, so a
   retried call cannot queue the same change twice. A *batch* (records an agent
   read through its own connectors, with the source they came from) is one
   proposal, approved or rejected as a unit; records that would change nothing
   are dropped, so re-proposing unchanged data queues nothing.
4. **Human approval.** ``ettle proposals approve`` applies it. The approver must
   be named, must differ from the proposer, and must run it interactively (or
   set ``ETTLE_APPROVE_NONINTERACTIVE=1`` in a script they control). A gate
   decision is re-checked at approval time: a "go" on a failing gate is refused.
5. **Audit.** Every agent write attempt (allowed or denied) and every resolution
   is appended to a hash-chained audit stream. ``ettle audit verify`` checks it.
"""

from __future__ import annotations

import os
import re
import sys
from datetime import date, datetime, timezone
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ettle.errors import EttleError
from ettle.fold import fold
from ettle.gates import check_gate, current_phase, load_gates
from ettle.model import (
    KIND_NAME_RE,
    Event,
    canonical,
    coerce_fields,
    digest,
    utcnow,
    validate_object,
)
from ettle.workspace import Workspace

NONINTERACTIVE_ENV = "ETTLE_APPROVE_NONINTERACTIVE"
GENESIS = "0" * 64


DEFAULT_AGENT_KINDS = (
    "test_run", "evidence", "calibration", "hazard", "requirement", "dataset", "model",
    "interface", "issue", "document", "part",
)


class AgentPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposals: bool = Field(True, description="Kill switch: false hides and refuses every agent write tool.")
    projects: list[str] = Field(default_factory=lambda: ["*"])
    kinds: list[str] = Field(
        default_factory=lambda: list(DEFAULT_AGENT_KINDS)
    )
    gate_decisions: bool = True
    waivers: bool = False
    max_open_proposals: int = 25
    batches: bool = Field(True, description="May agents propose batch imports (propose_batch, propose_import).")
    max_batch_records: int = Field(500, ge=1, description="Most records in one batch proposal.")


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    agents: AgentPolicy = Field(default_factory=AgentPolicy)


DEFAULT_POLICY_YAML = """\
# What agents may propose. Agents can only propose: a person approves every
# change with `ettle proposals approve`. There is no automatic tier.
version: 1
agents:
  proposals: true          # kill switch for every agent write tool
  projects: ["*"]          # projects agents may propose changes to
  kinds: [test_run, evidence, calibration, hazard, requirement, dataset, model,
          interface, issue, document, part]
  gate_decisions: true     # may agents propose a go/no-go decision
  waivers: false           # may agents propose waivers of gate items
  max_open_proposals: 25   # per project
  batches: true            # may agents propose batch imports (one proposal, approved as a unit)
  max_batch_records: 500   # most records in one batch
"""


def load_policy(ws: Workspace) -> Policy:
    p = ws.policy_path()
    if not p.exists():
        return Policy()
    try:
        return Policy.model_validate(yaml.safe_load(p.read_text()) or {})
    except (ValidationError, yaml.YAMLError) as e:
        raise EttleError("validation_error", f"bad policy.yaml: {e}") from e


# --------------------------------------------------------------------------- audit


def _now() -> datetime:
    return utcnow()


def _tip(recs: list[dict]) -> str:
    """The newest record that nothing points at yet (the head of the chain)."""
    referenced = {r.get("prev") for r in recs}
    tips = [r for r in recs if r.get("hash") not in referenced]
    return tips[-1]["hash"] if tips else GENESIS


def append_audit(ws: Workspace, slug: str, entry: dict[str, Any]) -> dict[str, Any]:
    store = ws.store(slug)
    recs = store.read("audit")
    rec = {"ts": _now().isoformat(), "prev": _tip(recs), **entry}
    rec["id"] = "au-" + digest(rec, 20)
    rec["hash"] = digest({k: v for k, v in rec.items() if k != "hash"})
    store.append("audit", [rec])
    return rec


def verify_audit(ws: Workspace, slug: str) -> dict[str, Any]:
    """Every record's hash matches its content and points at a known record.
    After a git merge the chain may branch; that is reported, not an error."""
    recs = ws.store(slug).read("audit")
    hashes = {GENESIS} | {r.get("hash") for r in recs}
    bad = []
    prevs: dict[str, int] = {}
    for r in recs:
        want = digest({k: v for k, v in r.items() if k != "hash"})
        if r.get("hash") != want:
            bad.append({"id": r.get("id"), "problem": "hash does not match content"})
        if r.get("prev") not in hashes or r.get("prev") == r.get("hash"):
            bad.append({"id": r.get("id"), "problem": "points at an unknown record"})
        prevs[r.get("prev")] = prevs.get(r.get("prev"), 0) + 1
    forks = sum(1 for n in prevs.values() if n > 1)
    return {"records": len(recs), "ok": not bad, "problems": bad, "merged_branches": forks}


# --------------------------------------------------------------------------- proposals

ProposalType = Literal["record", "gate_decision", "waiver", "batch"]
CONNECTOR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,40}$")
SOURCE_KEYS = {"connector", "uri", "retrieved_at", "note"}
RECORD_KEYS = {"kind", "id", "fields", "source_uri"}


class Proposal(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: Literal["proposal"] = "proposal"
    id: str
    ts: str
    project: str
    action: ProposalType
    payload: dict[str, Any]
    rationale: str
    proposed_by: str
    status: str = "open"
    resolved_by: Optional[str] = None
    resolved_at: Optional[str] = None
    resolution_reason: Optional[str] = None
    event_ids: list[str] = Field(default_factory=list)


def list_proposals(ws: Workspace, slug: str, status: str | None = None) -> list[Proposal]:
    props: dict[str, Proposal] = {}
    for r in ws.store(slug).read("proposals"):
        if r.get("type") == "proposal":
            props[r["id"]] = Proposal.model_validate(r)
        elif r.get("type") == "resolution" and r.get("id") in props:
            p = props[r["id"]]
            p.status = r["status"]
            p.resolved_by = r.get("by")
            p.resolved_at = r.get("ts")
            p.resolution_reason = r.get("reason")
            p.event_ids = r.get("event_ids") or []
    out = sorted(props.values(), key=lambda p: (p.ts, p.id))
    return [p for p in out if status is None or p.status == status]


def _allowed(pol: Policy, slug: str, action: str, payload: dict) -> str | None:
    a = pol.agents
    if not a.proposals:
        return "agent proposals are switched off in policy.yaml (agents.proposals: false)"
    if "*" not in a.projects and slug not in a.projects:
        return f"policy.yaml does not let agents propose changes to project {slug!r}"
    if action == "record" and payload["kind"] not in a.kinds:
        return f"policy.yaml does not let agents propose {payload['kind']} records (allowed: {', '.join(a.kinds)})"
    if action == "gate_decision" and not a.gate_decisions:
        return "policy.yaml does not let agents propose gate decisions"
    if action == "waiver" and not a.waivers:
        return "policy.yaml does not let agents propose waivers"
    if action == "batch":
        if not a.batches:
            return "policy.yaml does not let agents propose batch imports (agents.batches: false)"
        bad = sorted({k for k in payload.get("kinds", []) if k not in a.kinds})
        if bad:
            return f"policy.yaml does not let agents propose {', '.join(bad)} records (allowed: {', '.join(a.kinds)})"
    return None


def _clean_source(src: Any) -> dict[str, Any]:
    if not isinstance(src, dict):
        raise EttleError("invalid_args", "source must be an object: {connector, uri, retrieved_at}")
    extra = sorted(set(src) - SOURCE_KEYS)
    if extra:
        raise EttleError("invalid_args", f"unknown source keys: {', '.join(extra)}", {"allowed": sorted(SOURCE_KEYS)})
    conn, uri, when = src.get("connector"), src.get("uri"), src.get("retrieved_at")
    if not isinstance(conn, str) or not CONNECTOR_RE.match(conn):
        raise EttleError("invalid_args", "source.connector must name the connector you read with, e.g. jira, gdrive, github, slack")
    if not isinstance(uri, str) or not uri.strip():
        raise EttleError("invalid_args", "source.uri must say what was read: a URL, a query or an id")
    if not isinstance(when, str):
        raise EttleError("invalid_args", "source.retrieved_at must be an ISO 8601 time, e.g. 2027-02-25T09:30:00Z")
    try:
        t = datetime.fromisoformat(when.strip().replace("Z", "+00:00"))
    except ValueError as e:
        raise EttleError("invalid_args", f"bad source.retrieved_at {when!r}: use ISO 8601") from e
    t = t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)
    out = {"connector": conn, "uri": uri.strip(), "retrieved_at": t.isoformat().replace("+00:00", "Z")}
    if src.get("note"):
        out["note"] = str(src["note"])
    return out


def _clean_batch(ws: Workspace, slug: str, payload: dict, max_records: int) -> tuple[dict, int]:
    """Validate a batch and keep only what would change. Returns the clean payload and
    how many records were dropped as unchanged."""
    source = _clean_source(payload.get("source"))
    records = payload.get("records")
    if not isinstance(records, list) or not records:
        raise EttleError("invalid_args", "records must be a non-empty list of {kind, id, fields}")
    if len(records) > max_records:
        raise EttleError("invalid_args", f"{len(records)} records in one batch; the limit is {max_records} (max_batch_records)")
    st = fold(ws.store(slug).events())
    sk = f"import:{source['connector']}"
    seen: set[str] = set()
    problems: dict[str, list[str]] = {}
    kept: list[dict] = []
    unchanged = 0
    for i, r in enumerate(records):
        where = f"records[{i}]"
        if not isinstance(r, dict):
            problems[where] = ["must be an object {kind, id, fields}"]
            continue
        extra = sorted(set(r) - RECORD_KEYS)
        kind, oid, fields = r.get("kind"), r.get("id"), r.get("fields")
        if extra:
            problems[where] = [f"unknown keys: {', '.join(extra)} (allowed: {', '.join(sorted(RECORD_KEYS))})"]
            continue
        if not isinstance(kind, str) or not KIND_NAME_RE.match(kind):
            problems[where] = [f"bad kind {kind!r}"]
            continue
        if not isinstance(oid, str) or not oid.strip():
            problems[where] = ["needs an id taken from the source (an issue key, a part number, a document id)"]
            continue
        ref = f"{kind}:{oid}"
        if ref in seen:
            problems[ref] = ["appears twice in the batch"]
            continue
        seen.add(ref)
        if not isinstance(fields, dict) or "id" in fields:
            problems[ref] = ["fields must be an object without id"]
            continue
        fields = {k: v for k, v in coerce_fields(kind, fields).items() if v is not None}
        obj = st.get(ref)
        before = st.contributed.get((sk, ref), {})
        current = obj.fields if obj is not None and not obj.retired else {}
        delta = {k: v for k, v in fields.items()
                 if canonical(v) != canonical(before.get(k)) and canonical(v) != canonical(current.get(k))}
        probs = validate_object(kind, oid, {**current, **fields})
        if probs:
            problems[ref] = probs
            continue
        if not delta and obj is not None and not obj.retired:
            unchanged += 1
            continue
        rec = {"kind": kind, "id": oid, "fields": delta or fields}
        if r.get("source_uri"):
            rec["source_uri"] = str(r["source_uri"])
        kept.append(rec)
    if problems:
        raise EttleError("validation_error", f"{len(problems)} of {len(records)} records would not be valid; nothing was queued",
                         {"problems": problems, "hint": "map only fields the source states; see `schema` for allowed values"})
    return {"source": source, "records": kept}, unchanged


def _validate_payload(ws: Workspace, slug: str, action: str, payload: dict) -> dict:
    if action == "record":
        kind, oid = payload.get("kind"), payload.get("id")
        if not isinstance(kind, str) or not KIND_NAME_RE.match(kind):
            raise EttleError("invalid_args", f"bad kind {kind!r}")
        if not isinstance(oid, str) or not oid.strip():
            raise EttleError("invalid_args", "a record needs an id")
        fields = payload.get("fields") or {}
        if not isinstance(fields, dict) or "id" in fields:
            raise EttleError("invalid_args", "fields must be an object without id")
        fields = coerce_fields(kind, fields)
        st = fold(ws.store(slug).events())
        existing = st.get(f"{kind}:{oid}")
        merged = {**(existing.fields if existing else {}), **fields}
        probs = validate_object(kind, oid, merged)
        if probs:
            raise EttleError("validation_error", f"{kind}:{oid} would not be valid", {"problems": probs})
        return {"kind": kind, "id": oid, "fields": fields}
    cfg = ws.project(slug)
    gates = load_gates(ws.project_dir(slug) / cfg.gates)
    gate = gates.get(str(payload.get("gate")))
    if action == "gate_decision":
        if payload.get("decision") not in ("go", "no_go"):
            raise EttleError("invalid_args", "decision must be go or no_go")
        return {"gate": gate.id, "decision": payload["decision"]}
    item = next((i for i in gate.requires if i.id == payload.get("item")), None)
    if item is None:
        raise EttleError("not_found", f"gate {gate.id} has no item {payload.get('item')!r}")
    if not item.waivable:
        raise EttleError("policy_denied", f"{gate.id}/{item.id} cannot be waived")
    exp = payload.get("expires_on")
    if exp:
        date.fromisoformat(str(exp))
    return {"gate": gate.id, "item": item.id, "expires_on": exp}


def _policy_view(action: str, payload: dict) -> dict:
    if action == "record":
        return {"kind": payload.get("kind")}
    if action == "batch":
        recs = payload.get("records") if isinstance(payload.get("records"), list) else []
        return {"kinds": [r.get("kind") for r in recs if isinstance(r, dict) and isinstance(r.get("kind"), str)]}
    return payload


def propose(ws: Workspace, slug: str, action: str, payload: dict, rationale: str, proposed_by: str,
            tool: str | None = None, dry_run: bool = False) -> dict[str, Any]:
    """Queue a proposal from an agent. Never changes the lifecycle record.

    ``dry_run`` (batches only) validates and reports what would be queued, without
    queuing or auditing anything."""
    ws.project_dir(slug)
    if not rationale or not rationale.strip():
        raise EttleError("invalid_args", "a proposal needs a rationale")
    pol = load_policy(ws)
    audit_base = {"actor": proposed_by, "tool": tool or f"propose_{action}", "input_digest": digest(payload, 16)}
    if action == "batch" and isinstance(payload.get("source"), dict):
        audit_base["source"] = {k: payload["source"].get(k) for k in ("connector", "uri", "retrieved_at")}
    why = _allowed(pol, slug, action, _policy_view(action, payload))
    if why:
        if not dry_run:
            append_audit(ws, slug, {**audit_base, "decision": "denied", "reason": why})
        raise EttleError("policy_denied", why)
    unchanged = 0
    try:
        if action == "batch":
            clean, unchanged = _clean_batch(ws, slug, payload, pol.agents.max_batch_records)
        else:
            clean = _validate_payload(ws, slug, action, payload)
    except EttleError as e:
        if not dry_run:
            append_audit(ws, slug, {**audit_base, "decision": "denied", "reason": e.message})
        raise
    if action == "waiver":
        clean["reason"] = rationale
    if action == "batch":
        audit_base["source"] = clean["source"]
        if not clean["records"]:
            return {"proposal": None, "queued": False, "duplicate": False, "unchanged": unchanged, "dry_run": dry_run,
                    "note": "every record matches what the record already holds; nothing to propose"}
    # the retrieval time is provenance, not content: the same data read again is the same proposal
    ident = clean if action != "batch" else {**clean, "source": {k: v for k, v in clean["source"].items() if k != "retrieved_at"}}
    pid = "pr-" + digest({"project": slug, "action": action, "payload": ident}, 12)
    existing = {p.id: p for p in list_proposals(ws, slug)}
    if dry_run:
        return {"proposal": None, "queued": False, "dry_run": True, "would_propose": clean,
                "duplicate": pid in existing and existing[pid].status == "open", "unchanged": unchanged}
    if pid in existing and existing[pid].status == "open":
        out = {"proposal": existing[pid].model_dump(), "duplicate": True}
        if action == "batch":
            out.update(queued=False, unchanged=unchanged)
        return out
    open_n = sum(1 for p in existing.values() if p.status == "open")
    if open_n >= pol.agents.max_open_proposals:
        why = f"{open_n} proposals are already open (max_open_proposals: {pol.agents.max_open_proposals})"
        append_audit(ws, slug, {**audit_base, "decision": "denied", "reason": why})
        raise EttleError("policy_denied", why)
    if pid in existing:  # resolved before: re-proposing gets a fresh id
        pid = "pr-" + digest({"p": pid, "ts": _now().isoformat()}, 12)
    prop = Proposal(
        id=pid, ts=_now().isoformat(), project=slug, action=action, payload=clean,
        rationale=rationale.strip(), proposed_by=proposed_by,
    )
    ws.store(slug).append("proposals", [prop.model_dump(exclude_none=True)])
    extra = {"records": len(clean["records"])} if action == "batch" else {}
    append_audit(ws, slug, {**audit_base, "decision": "proposed", "proposal": pid, **extra})
    out = {
        "proposal": prop.model_dump(),
        "duplicate": False,
        "next": f"a person reviews it with `ettle proposals show {slug} {pid}` and runs: "
                f"ettle proposals approve {slug} {pid} --by <their-handle>",
    }
    if action == "batch":
        out.update(queued=True, unchanged=unchanged)
    return out


def _require_human() -> None:
    if os.environ.get(NONINTERACTIVE_ENV) == "1":
        return
    if not sys.stdin.isatty():
        raise EttleError(
            "policy_denied",
            "approving or rejecting needs an interactive terminal",
            {"hint": f"run it yourself in a terminal, or set {NONINTERACTIVE_ENV}=1 in a script you control"},
        )


def _get_open(ws: Workspace, slug: str, pid: str) -> Proposal:
    props = {p.id: p for p in list_proposals(ws, slug)}
    p = props.get(pid) or next((x for x in props.values() if x.id.startswith(pid)), None)
    if p is None:
        raise EttleError("not_found", f"no proposal {pid!r} in {slug}")
    if p.status != "open":
        raise EttleError("conflict", f"proposal {p.id} is already {p.status}")
    return p


def decision_event(ws: Workspace, slug: str, gate_id: str, decision: str, by: str, reason: str | None,
                   as_of: date, source: str = "manual", locator: str | None = None) -> Event:
    """Build a gate decision event. A "go" is refused unless the gate passes."""
    cfg = ws.project(slug)
    gates = load_gates(ws.project_dir(slug) / cfg.gates)
    st = fold(ws.store(slug).events())
    phase = current_phase(gates, cfg.phase, st)
    from ettle.programme import Programme

    res = check_gate(st, gates, gate_id, as_of, phase, programme=Programme(ws), project=slug)
    if decision == "go":
        if not res["passed"]:
            raise EttleError(
                "conflict", f"gate {gate_id} does not pass; a go cannot be recorded",
                {"blocking": res["blocking"], "hint": "record the missing evidence, or waive waivable items with `ettle gate waive`"},
            )
        if phase != res["from"]:
            raise EttleError("conflict", f"project is in phase {phase!r}; gate {gate_id} starts from {res['from']!r}")
    return Event(
        ts=_now(), project=slug, op="decide", kind="gate", object_id=gate_id, actor=by,
        data={
            "decision": decision, "reason": reason, "from": res["from"], "to": res["to"],
            "as_of": res["as_of"], "passed": res["passed"], "blocking": res["blocking"],
            "waived": res["waived"], "evidence_digest": res["evidence_digest"],
        },
        source=source, locator=locator,
    ).with_id()


def approve(ws: Workspace, slug: str, pid: str, by: str, as_of: date, reason: str | None = None) -> dict[str, Any]:
    _require_human()
    if not by or not by.strip():
        raise EttleError("invalid_args", "--by is required: name who approves")
    p = _get_open(ws, slug, pid)
    if by == p.proposed_by:
        raise EttleError("policy_denied", "the proposer cannot approve their own proposal")
    store = ws.store(slug)
    if p.action == "batch":
        evs = batch_events(ws, slug, p, by)
        store.append_events(evs)
        ids = [e.id for e in evs]
        store.append("proposals", [{"type": "resolution", "id": p.id, "ts": _now().isoformat(),
                                    "status": "approved", "by": by, "reason": reason, "event_ids": ids}])
        append_audit(ws, slug, {"actor": by, "tool": "approve", "decision": "approved", "proposal": p.id,
                                "proposed_by": p.proposed_by, "event_ids": ids, "source": p.payload["source"]})
        return {"proposal": p.id, "status": "approved", "event_ids": ids}
    if p.action == "record":
        ev = Event(
            ts=_now(), project=slug, op="upsert", kind=p.payload["kind"], object_id=p.payload["id"],
            data=p.payload["fields"], source="proposal", source_key="proposals", locator=p.id, actor=by,
        ).with_id()
    elif p.action == "gate_decision":
        ev = decision_event(ws, slug, p.payload["gate"], p.payload["decision"], by,
                            reason or p.rationale, as_of, source="proposal", locator=p.id)
    else:
        ev = Event(
            ts=_now(), project=slug, op="upsert", kind="waiver",
            object_id=f"{p.payload['gate']}/{p.payload['item']}",
            data={"gate": p.payload["gate"], "item": p.payload["item"], "reason": p.payload.get("reason"),
                  "by": by, "expires_on": p.payload.get("expires_on"), "status": "active"},
            source="proposal", source_key="proposals", locator=p.id, actor=by,
        ).with_id()
    store.append_events([ev])
    store.append("proposals", [{"type": "resolution", "id": p.id, "ts": _now().isoformat(),
                                "status": "approved", "by": by, "reason": reason, "event_ids": [ev.id]}])
    append_audit(ws, slug, {"actor": by, "tool": "approve", "decision": "approved", "proposal": p.id,
                            "proposed_by": p.proposed_by, "event_ids": [ev.id]})
    return {"proposal": p.id, "status": "approved", "event_ids": [ev.id]}


def batch_events(ws: Workspace, slug: str, p: Proposal, by: str) -> list[Event]:
    """The events an approved batch writes, one upsert per record, each carrying where
    it was read. Records are checked again against the record as it is now."""
    src = p.payload["source"]
    st = fold(ws.store(slug).events())
    now = _now()
    problems: dict[str, list[str]] = {}
    out = []
    for r in p.payload["records"]:
        obj = st.get(f"{r['kind']}:{r['id']}")
        current = obj.fields if obj is not None and not obj.retired else {}
        probs = validate_object(r["kind"], r["id"], {**current, **r["fields"]})
        if probs:
            problems[f"{r['kind']}:{r['id']}"] = probs
            continue
        prov = {"connector": src["connector"], "uri": src["uri"], "retrieved_at": src["retrieved_at"],
                "proposal": p.id, "proposed_by": p.proposed_by}
        if r.get("source_uri"):
            prov["record_uri"] = r["source_uri"]
        out.append(Event(
            ts=now, project=slug, op="upsert", kind=r["kind"], object_id=r["id"], data=r["fields"],
            source="import", source_key=f"import:{src['connector']}", locator=r.get("source_uri") or src["uri"],
            actor=by, provenance=prov,
        ).with_id())
    if problems:
        raise EttleError("conflict", "the record has changed since this batch was proposed; some records would no longer be valid",
                         {"problems": problems, "hint": "reject it and import again"})
    return out


def reject(ws: Workspace, slug: str, pid: str, by: str, reason: str) -> dict[str, Any]:
    _require_human()
    if not by or not reason:
        raise EttleError("invalid_args", "--by and --reason are required")
    p = _get_open(ws, slug, pid)
    ws.store(slug).append("proposals", [{"type": "resolution", "id": p.id, "ts": _now().isoformat(),
                                         "status": "rejected", "by": by, "reason": reason}])
    append_audit(ws, slug, {"actor": by, "tool": "reject", "decision": "rejected", "proposal": p.id,
                            "proposed_by": p.proposed_by, "reason": reason})
    return {"proposal": p.id, "status": "rejected"}
