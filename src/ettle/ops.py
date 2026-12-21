"""Operations shared by the CLI and the MCP server. Each returns plain JSON data."""

from __future__ import annotations

from datetime import date
from typing import Any

from ettle.errors import EttleError
from ettle.fold import fold
from ettle.gates import check_gate, current_phase, load_gates, next_gates, verify_decision
from ettle.model import KINDS, Event, coerce_fields, json_schemas, split_ref, utcnow
from ettle.snapshot import build_snapshot, resolve_as_of
from ettle.where import failures
from ettle.workspace import Workspace

MAX_LIMIT = 500


def _gates(ws: Workspace, slug: str):
    cfg = ws.project(slug)
    return cfg, load_gates(ws.project_dir(slug) / cfg.gates)


def projects(ws: Workspace) -> dict[str, Any]:
    out = []
    for slug in ws.project_slugs():
        cfg, gates = _gates(ws, slug)
        st = fold(ws.store(slug).events())
        phase = current_phase(gates, cfg.phase, st)
        out.append({
            "project": slug, "name": cfg.name, "phase": phase,
            "next_gates": [g.id for g in next_gates(gates, phase)], "events": st.events,
        })
    return {"projects": out, "store": ws.config.store}


def status(ws: Workspace, slug: str, as_of: Any = None) -> dict[str, Any]:
    return build_snapshot(ws, slug, as_of)


def gate_list(ws: Workspace, slug: str) -> dict[str, Any]:
    cfg, gates = _gates(ws, slug)
    st = fold(ws.store(slug).events())
    return {
        "project": slug,
        "phases": gates.phases,
        "current_phase": current_phase(gates, cfg.phase, st),
        "gates": [
            {"gate": g.id, "title": g.title, "from": g.from_phase, "to": g.to_phase,
             "items": [{"id": i.id, "say": i.say, "level": i.level, "waivable": i.waivable, "check": i.check}
                       for i in g.requires]}
            for g in gates.gates
        ],
    }


def gate_check(ws: Workspace, slug: str, gate: str | None = None, to_phase: str | None = None,
               as_of: Any = None) -> dict[str, Any]:
    """Check one gate; with no gate, the gate(s) out of the current phase, or the
    gate into ``to_phase`` ("can we start field testing?" -> to_phase=field)."""
    cfg, gates = _gates(ws, slug)
    st = fold(ws.store(slug).events())
    phase = current_phase(gates, cfg.phase, st)
    d = resolve_as_of(ws, slug, as_of)
    if gate:
        ids = [gates.get(gate).id]
    elif to_phase:
        ids = [g.id for g in gates.gates if g.to_phase == to_phase]
        if not ids:
            raise EttleError("not_found", f"no gate leads to phase {to_phase!r}", {"phases": gates.phases})
    else:
        ids = [g.id for g in next_gates(gates, phase)]
        if not ids:
            return {"project": slug, "current_phase": phase, "results": [], "note": "no gate leads out of this phase"}
    results = [check_gate(st, gates, i, d, phase) for i in ids]
    return {"project": slug, "current_phase": phase, "passed": all(r["passed"] for r in results), "results": results}


def gate_verify(ws: Workspace, slug: str, gate: str, as_of: Any = None) -> dict[str, Any]:
    _, gates = _gates(ws, slug)
    return verify_decision(fold(ws.store(slug).events()), gates, gate, resolve_as_of(ws, slug, as_of))


def _parse_where(pairs: list[str] | dict | None) -> dict[str, Any]:
    if isinstance(pairs, dict) or pairs is None:
        return pairs or {}
    out: dict[str, Any] = {}
    for p in pairs:
        if "=" not in p:
            raise EttleError("invalid_args", f"bad --where {p!r}: use field=value")
        k, v = p.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def query(ws: Workspace, slug: str, kind: str, where: Any = None, limit: int = 100,
          include_retired: bool = False, as_of: Any = None) -> dict[str, Any]:
    limit = max(1, min(int(limit), MAX_LIMIT))
    st = fold(ws.store(slug).events())
    w = _parse_where(where)
    ctx = {"as_of": resolve_as_of(ws, slug, as_of)}
    objs = [o for o in st.of_kind(kind, include_retired) if not failures(o, w, ctx)]
    return {
        "project": slug, "kind": kind, "where": w, "total": len(objs), "limit": limit,
        "objects": [o.to_dict() for o in objs[:limit]],
    }


def show(ws: Workspace, slug: str, ref: str, history: bool = True) -> dict[str, Any]:
    split_ref(ref)
    evs = ws.store(slug).events()
    st = fold(evs)
    o = st.get(ref)
    if o is None:
        raise EttleError("not_found", f"no {ref} in {slug}")
    d = o.to_dict()
    if history:
        d["history"] = [
            e.model_dump(mode="json", exclude_none=True, exclude={"project", "kind", "object_id", "v"})
            for e in sorted(evs, key=lambda e: (e.ts, e.id)) if e.ref == ref
        ]
    links_in = sorted(
        x.ref for x in st.objects.values()
        if not x.retired and x.ref != ref and ref in _mentions(x)
    )
    d["referenced_by"] = links_in
    return d


def _mentions(o) -> set[str]:
    from ettle.fold import _refs_of

    return set(_refs_of(o))


def log(ws: Workspace, slug: str, limit: int = 50, kind: str | None = None, since: str | None = None) -> dict[str, Any]:
    limit = max(1, min(int(limit), MAX_LIMIT))
    evs = sorted(ws.store(slug).events(), key=lambda e: (e.ts, e.id))
    if kind:
        evs = [e for e in evs if e.kind == kind]
    if since:
        evs = [e for e in evs if e.ts.isoformat() >= since]
    return {"project": slug, "total": len(evs),
            "events": [e.model_dump(mode="json", exclude_none=True) for e in evs[-limit:]]}


def schema(kind: str | None = None) -> dict[str, Any]:
    s = json_schemas()
    if kind:
        if kind not in s:
            raise EttleError("not_found", f"no kind {kind!r}", {"kinds": sorted(s)})
        return {"kind": kind, "schema": s[kind]}
    return {"kinds": sorted(KINDS), "schemas": s}


def record(ws: Workspace, slug: str, kind: str, oid: str, fields: dict[str, Any], by: str | None,
           retire: bool = False) -> dict[str, Any]:
    """A person records a fact directly (the CLI only; agents use proposals)."""
    ws.project_dir(slug)
    ev = Event(
        ts=utcnow(), project=slug, op="retire" if retire else "upsert",
        kind=kind, object_id=oid, data={} if retire else coerce_fields(kind, fields),
        source="manual", source_key="manual", actor=by,
    ).with_id()
    ws.store(slug).append_events([ev])
    st = fold(ws.store(slug).events())
    o = st.get(f"{kind}:{oid}")
    from ettle.model import validate_object

    return {"event": ev.model_dump(mode="json", exclude_none=True),
            "object": o.to_dict() if o else None,
            "problems": [] if retire or o is None else validate_object(kind, oid, o.fields)}


def parse_as_of(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None
