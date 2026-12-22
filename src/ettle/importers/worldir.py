"""worldir JSON to ettle records.

worldir compiles CAD (STEP) into a typed engineering IR. Two of its outputs
matter to a robot-cell project (see worldir's ``docs/json-output.md``):

* ``worldir.cell.v1`` (``worldir cell --json``, MCP ``cell_requirements``):
  reach, repeatability, degrees of freedom and drivers the assembly asks of a
  robot. Each stated value becomes a draft ``requirement``; the whole answer,
  with its abstentions and robot classes, becomes one ``evidence`` record.
* ``worldir.dfm.v1`` (``worldir dfm --json``, MCP ``dfm_findings``):
  design-for-manufacture findings on made parts. One ``evidence`` record of
  type ``dfm_report`` with the counts and every finding.

Ids are stable for a given source file (``<PREFIX>-REACH``, ``<PREFIX>-CELL``,
``<PREFIX>-DFM``), so importing a new run of the same file updates the same
objects. Options: ``id_prefix`` (default: the source file name),
``priority`` and ``verification`` for the requirements (worldir does not say how
a requirement will be verified, so ettle does not either unless told),
``supports`` for the DFM report.
"""

from __future__ import annotations

import re
from typing import Any

from ettle.errors import EttleError

SCHEMAS = ("worldir.cell.v1", "worldir.dfm.v1")


def _prefix(payload: dict, options: dict) -> str:
    if options.get("id_prefix"):
        return str(options["id_prefix"])
    name = str((payload.get("source") or {}).get("file") or "worldir")
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-").upper() or "WORLDIR"


def _tool(payload: dict) -> str | None:
    c = payload.get("compiler") or {}
    if not c:
        return None
    return f"{c.get('name', 'worldir')} {c.get('version', '?')} ({c.get('ir', '?')})"


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _common(payload: dict, uri: str | None) -> dict[str, Any]:
    src = payload.get("source") or {}
    out: dict[str, Any] = {"uri": uri or src.get("file"), "tool": _tool(payload)}
    if src.get("file"):
        out["source_file"] = src["file"]
    if src.get("blake3"):
        out["blake3"] = src["blake3"]
    if payload.get("abstentions"):
        out["abstentions"] = [
            {"what": a.get("what"), "reason": a.get("reason")} for a in payload["abstentions"] if isinstance(a, dict)
        ]
    return {k: v for k, v in out.items() if v not in (None, [], {})}


def _requirement(rid: str, title: str, text: str, metric: str, value: Any, unit: str | None,
                 options: dict, extra: dict | None = None) -> dict[str, Any]:
    f: dict[str, Any] = {
        "title": title, "text": text, "status": "draft",
        "metric": metric, "value": value, "derived_from": f"worldir.cell.v1 {metric}",
    }
    if unit:
        f["unit"] = unit
    if options.get("priority"):
        f["priority"] = options["priority"]
    if options.get("verification"):
        v = options["verification"]
        f["verification"] = v if isinstance(v, list) else [v]
    f.update(extra or {})
    return {"kind": "requirement", "id": rid, "fields": f}


def cell(payload: dict, options: dict, uri: str | None) -> list[dict[str, Any]]:
    p = _prefix(payload, options)
    src = (payload.get("source") or {}).get("file") or "the assembly"
    reqs: list[dict[str, Any]] = []
    reach = _num(payload.get("reach_mm"))
    if reach is not None:
        reqs.append(_requirement(
            f"{p}-REACH", f"Reach for {src}",
            f"The robot reaches at least {reach:g} mm from the centre of the work "
            "(worldir's lower bound, from instance origins).",
            "reach_mm", reach, "mm", options,
            {"envelope_mm": payload.get("envelope_mm")} if payload.get("envelope_mm") else None))
    rep = _num(payload.get("repeatability_mm"))
    if rep is not None:
        extra = {k: payload[k] for k in ("tightest_fit", "median_clearance_mm") if payload.get(k) is not None}
        reqs.append(_requirement(
            f"{p}-REPEATABILITY", f"Repeatability for {src}",
            f"Positioning repeatability of ±{rep:g} mm or better (a quarter of the tightest clearance "
            "at an identified fastener).",
            "repeatability_mm", rep, "mm", options, extra))
    dof = payload.get("dof")
    if isinstance(dof, int):
        n = len(payload.get("approaches") or [])
        reqs.append(_requirement(
            f"{p}-DOF", f"Degrees of freedom for {src}",
            f"At least {dof} degrees of freedom" + (f": screws drive along {n} direction(s)." if n else "."),
            "dof", dof, None, options, {"approach_directions": n} if n else None))
    drivers = [d for d in payload.get("drivers") or [] if isinstance(d, dict) and d.get("tool")]
    if drivers:
        tools = ", ".join(f"{d['tool']} ({d.get('operations', '?')} operations)" for d in drivers)
        reqs.append(_requirement(
            f"{p}-DRIVERS", f"End-effector drivers for {src}",
            f"The end effector drives: {tools}.", "drivers", [d["tool"] for d in drivers], None, options))
    payload_g = _num(payload.get("payload_g"))
    if payload_g is not None:
        reqs.append(_requirement(
            f"{p}-PAYLOAD", f"Payload for {src}",
            f"The robot carries at least {payload_g:g} g" + (f" ({payload['heaviest_part']})." if payload.get("heaviest_part") else "."),
            "payload_g", payload_g, "g", options))
    ev = _common(payload, uri)
    ev.update({
        "type": "cad_analysis",
        "title": f"worldir cell requirements for {src}",
        "supports": [f"requirement:{r['id']}" for r in reqs],
    })
    for k in ("robot_classes", "dof", "screw_ops", "place_ops"):
        if payload.get(k) not in (None, []):
            ev[k] = payload[k]
    if payload.get("notes"):
        ev["caveats"] = list(payload["notes"])  # worldir's plain-language notes and assumptions
    return reqs + [{"kind": "evidence", "id": f"{p}-CELL", "fields": ev}]


def dfm(payload: dict, options: dict, uri: str | None) -> list[dict[str, Any]]:
    p = _prefix(payload, options)
    src = (payload.get("source") or {}).get("file") or "the assembly"
    findings = [
        {k: f.get(k) for k in ("rule", "severity", "part", "label", "detail", "basis", "holes") if f.get(k) is not None}
        for f in payload.get("findings") or [] if isinstance(f, dict)
    ]
    ev = _common(payload, uri)
    ev.update({
        "type": "dfm_report",
        "title": f"worldir DFM findings for {src}",
        "total": payload.get("total", len(findings)),
        "blocking": payload.get("blocking", sum(1 for f in findings if f.get("severity") == "blocking")),
        "advisory": payload.get("advisory", sum(1 for f in findings if f.get("severity") == "advisory")),
        "findings": findings,
        "skipped_identified_parts": len(payload.get("skipped_identified_parts") or []),
    })
    if len(findings) < int(ev["total"] or 0):
        ev["findings_truncated"] = True  # worldir dfm --limit cut the list; the counts are complete
    if options.get("supports"):
        s = options["supports"]
        ev["supports"] = s if isinstance(s, list) else [s]
    return [{"kind": "evidence", "id": f"{p}-DFM", "fields": ev}]


def convert(payload: Any, options: dict, uri: str | None = None) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise EttleError("invalid_args", "a worldir payload is a JSON object")
    schema = payload.get("schema")
    if schema == "worldir.cell.v1":
        return cell(payload, options, uri)
    if schema == "worldir.dfm.v1":
        return dfm(payload, options, uri)
    raise EttleError("invalid_args", f"unsupported worldir schema {schema!r}", {"supported": list(SCHEMAS)})
