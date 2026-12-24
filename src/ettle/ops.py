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
    from ettle.programme import Programme

    prog = Programme(ws)
    results = [check_gate(st, gates, i, d, phase, programme=prog, project=slug) for i in ids]
    return {"project": slug, "current_phase": phase, "passed": all(r["passed"] for r in results), "results": results}


def gate_verify(ws: Workspace, slug: str, gate: str, as_of: Any = None) -> dict[str, Any]:
    from ettle.programme import Programme

    _, gates = _gates(ws, slug)
    return verify_decision(fold(ws.store(slug).events()), gates, gate, resolve_as_of(ws, slug, as_of),
                           programme=Programme(ws), project=slug)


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
    if o.kind == "interface":
        d["verification"] = _verified_by(ws, st, o)
    return d


def _verified_by(ws: Workspace, st, o) -> list[dict[str, Any]]:
    """The test runs (or evidence) an interface names in verified_by, as they stand now."""
    from ettle.model import CROSS_REF_RE
    from ettle.programme import Programme

    prog = None
    out = []
    for r in o.get("verified_by") or []:
        if not isinstance(r, str):
            continue
        m = CROSS_REF_RE.match(r)
        target = None
        if m:
            prog = prog or Programme(ws)
            if m.group("project") in prog.slugs():
                target = prog.state(m.group("project")).get(f"{m.group('kind')}:{m.group('id')}")
        else:
            target = st.get(r if ":" in r else f"test_run:{r}")
        out.append({"ref": r, "found": target is not None and not target.retired,
                    **({k: target.get(k) for k in ("stage", "result", "run_on") if target.get(k) is not None}
                       if target is not None else {})})
    return out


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


# --------------------------------------------------------------------------- imports and the programme


def programme_status(ws: Workspace, as_of: Any = None, limit: int = 50) -> dict[str, Any]:
    from ettle.programme import programme_status as _ps

    return _ps(ws, as_of, limit)


def tool_records(fmt: str, payload: Any, options: dict[str, Any] | None, uri: str | None,
                 raw: bytes | None = None) -> list[dict[str, Any]]:
    """Records for a Darg Labs tool's JSON (worldir, graith, haud); see ettle.importers."""
    from ettle import importers

    return importers.convert(fmt, payload, options, uri, raw)


def read_import_file(path: str, fmt: str = "auto", options: dict[str, Any] | None = None,
                     uri: str | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    """Read records to import from a file. Returns (records, source block found in the
    file or implied by the format, the format used).

    * ``records`` (``.jsonl``): one record per line, ``{kind, id, fields, source_uri}``;
      a line ``{"source": {...}}`` gives the source block.
    * ``records`` (``.json``): ``{"source": {...}, "records": [...]}`` (the arguments of
      the ``propose_batch`` tool) or a bare list of records.
    * ``worldir``, ``graith`` or ``haud``: one output of that tool, converted by ettle.importers.
    """
    import json
    from pathlib import Path

    from ettle import importers

    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as e:
        raise EttleError("not_found", f"cannot read {path}: {e}") from e
    text = raw.decode("utf-8")
    source: dict[str, Any] = {}
    if fmt == "auto" and p.suffix == ".jsonl":
        fmt = "records"
    if fmt == "records" and p.suffix == ".jsonl":
        records = []
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise EttleError("invalid_args", f"{path}:{n} is not JSON: {e}") from e
            if isinstance(obj, dict) and "source" in obj and "kind" not in obj:
                source = obj["source"]
            else:
                records.append(obj)
        return records, source, fmt
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise EttleError("invalid_args", f"{path} is not JSON: {e}") from e
    if fmt == "auto":
        fmt = importers.detect(data) or "records"
    if fmt == "records":
        if isinstance(data, list):
            return data, source, fmt
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            return data["records"], data.get("source") or {}, fmt
        raise EttleError("invalid_args", f"{path}: expected {{source, records}} or a list of records",
                         {"hint": "for a worldir, graith or haud output, pass --format worldir|graith|haud"})
    records = tool_records(fmt, data, options, uri or path, raw)
    return records, {"connector": fmt, "uri": uri or path}, fmt


def import_batch(ws: Workspace, slug: str, records: list, source: dict, rationale: str | None,
                 proposed_by: str, dry_run: bool = False, tool: str = "propose_batch") -> dict[str, Any]:
    """Queue records read from elsewhere as one proposal (see policy.propose, action batch)."""
    from ettle import policy

    src = source if isinstance(source, dict) else {}
    why = rationale or f"Imported from {src.get('connector', '?')}: {src.get('uri', '?')}"
    out = policy.propose(ws, slug, "batch", {"records": records, "source": source}, why, proposed_by,
                         tool=tool, dry_run=dry_run)
    withheld = [{"record": f"{r.get('kind')}:{r.get('id')}", **a}
                for r in records if isinstance(r, dict) and isinstance(r.get("fields"), dict)
                for a in r["fields"].get("abstentions") or [] if isinstance(a, dict)]
    if withheld:  # what the tool would not answer: passed on, never filled in
        out["withheld"] = withheld
    return out
