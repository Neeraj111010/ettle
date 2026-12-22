"""The state snapshot: where a project is, what is blocked, what the next gate needs.

Computed, never hand-edited, and deterministic for a given log and ``as_of``
date. ``ettle status --write`` saves it to ``state/snapshot.json`` and
``state/snapshot.md`` so its history shows up in git diffs.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from ettle.errors import EttleError
from ettle.fold import State, fold
from ettle.gates import check_gate, current_phase, load_gates, next_gates, verify_decision
from ettle.where import _as_date
from ettle.workspace import Workspace

SEV_ORDER = {"high": 0, "medium": 1, "low": 2}
CLOSED_PART = {"received", "cancelled"}


def resolve_as_of(ws: Workspace, slug: str, as_of: date | str | None) -> date:
    if isinstance(as_of, date):
        return as_of
    if as_of:
        try:
            return date.fromisoformat(as_of)
        except ValueError as e:
            raise EttleError("invalid_args", f"bad date {as_of!r}: use YYYY-MM-DD") from e
    cfg = ws.project(slug)
    return cfg.as_of or date.today()


def load_state(ws: Workspace, slug: str) -> State:
    return fold(ws.store(slug).events())


def _procurement(st: State, as_of: date) -> dict[str, Any]:
    open_parts, late, crit_days, longest = [], [], 0, None
    for p in st.of_kind("part"):
        status = p.get("status")
        if status in CLOSED_PART:
            continue
        open_parts.append(p.ref)
        eta = _as_date(p.get("eta"))
        lead = p.get("lead_time_days")
        if eta is None and isinstance(lead, int) and status in (None, "not_ordered", "quoted"):
            eta = as_of + timedelta(days=lead)
        need = _as_date(p.get("needed_by"))
        if eta is not None:
            days = (eta - as_of).days
            if days > crit_days:
                crit_days, longest = days, p.ref
            if need is not None and eta > need:
                late.append(
                    {
                        "ref": p.ref, "title": p.get("description") or p.get("title"),
                        "projected": eta.isoformat(), "needed_by": need.isoformat(),
                        "days_late": (eta - need).days, "critical": bool(p.get("critical")),
                        "status": status,
                    }
                )
    late.sort(key=lambda x: -x["days_late"])
    return {
        "open": len(open_parts),
        "late": late,
        "critical_path_days": crit_days,
        "critical_path_part": longest,
    }


def _fleet(st: State, as_of: date) -> tuple[list[dict], dict[str, dict[str, list[str]]]]:
    cals = st.of_kind("calibration")
    fleet = []
    fw: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for r in st.of_kind("robot"):
        if r.get("status") == "retired":
            continue
        latest: dict[str, dict] = {}
        for c in cals:
            if c.get("robot") not in (r.id, r.ref):
                continue
            t = str(c.get("type"))
            if t not in latest or str(c.get("performed_on") or "") >= str(latest[t].get("performed_on") or ""):
                latest[t] = {
                    "ref": c.ref, "performed_on": c.get("performed_on"),
                    "valid_until": c.get("valid_until"), "result": c.get("result"),
                }
        for c in latest.values():
            vu = _as_date(c.get("valid_until"))
            c["ok"] = c.get("result") == "pass" and (vu is None or vu >= as_of)
        for comp, ver in (r.get("firmware") or {}).items():
            fw[comp][str(ver)].append(r.id)
        fleet.append(
            {"robot": r.id, "status": r.get("status"), "firmware": r.get("firmware") or {}, "calibrations": latest}
        )
    drift = {c: dict(v) for c, v in fw.items() if len(v) > 1}
    return fleet, drift


def _tests(st: State) -> dict[str, Any]:
    by_stage: dict[str, Counter] = defaultdict(Counter)
    latest: dict[tuple[str, str], Any] = {}
    for t in st.of_kind("test_run"):
        stage = str(t.get("stage"))
        by_stage[stage][str(t.get("result"))] += 1
        for req in t.get("requirements") or []:
            k = (str(req).split(":")[-1], stage)
            prev = latest.get(k)
            if prev is None or str(t.get("run_on") or "") >= str(prev.get("run_on") or ""):
                latest[k] = t
    failing = sorted(
        {
            (f"requirement:{req}", stage, t.ref)
            for (req, stage), t in latest.items() if t.get("result") == "fail"
        }
    )
    return {
        "by_stage": {s: dict(c) for s, c in sorted(by_stage.items())},
        "failing_latest": [{"requirement": r, "stage": s, "test_run": t} for r, s, t in failing],
    }


def build_snapshot(ws: Workspace, slug: str, as_of: date | str | None = None, state: State | None = None,
                   programme: Any = None) -> dict[str, Any]:
    from ettle.programme import Programme

    cfg = ws.project(slug)
    as_of_d = resolve_as_of(ws, slug, as_of)
    st = state or load_state(ws, slug)
    gates = load_gates(ws.project_dir(slug) / cfg.gates)
    phase = current_phase(gates, cfg.phase, st)
    prog = programme or Programme(ws)
    nxt = [check_gate(st, gates, g.id, as_of_d, phase, programme=prog, project=slug) for g in next_gates(gates, phase)]
    attention: list[dict[str, Any]] = []

    hazards = st.of_kind("hazard")
    open_by_sev = Counter(str(h.get("severity")) for h in hazards if h.get("status") == "open")
    for h in hazards:
        if h.get("status") == "open" and h.get("severity") in ("high", "critical"):
            attention.append({"level": "high", "ref": h.ref, "what": f"open {h.get('severity')} hazard: {h.get('title') or h.get('description') or h.id}"})

    proc = _procurement(st, as_of_d)
    for p in proc["late"]:
        attention.append({
            "level": "high" if p["critical"] else "medium", "ref": p["ref"],
            "what": f"part arrives {p['projected']}, {p['days_late']} days after it is needed ({p['needed_by']})",
        })

    blocked = []
    for i in st.of_kind("issue"):
        if i.get("state") == "open" and i.get("blocked"):
            blocked.append({"ref": i.ref, "title": i.get("title"), "url": i.get("url"), "refs": i.get("refs") or []})
            attention.append({"level": "medium", "ref": i.ref, "what": f"blocked: {i.get('title')}"})

    fleet, drift = _fleet(st, as_of_d)
    for r in fleet:
        for t, c in r["calibrations"].items():
            vu = _as_date(c.get("valid_until"))
            if c.get("result") == "fail":
                attention.append({"level": "medium", "ref": c["ref"], "what": f"{r['robot']} {t} calibration failed"})
            elif vu is not None and vu < as_of_d:
                attention.append({"level": "medium", "ref": c["ref"], "what": f"{r['robot']} {t} calibration expired {vu.isoformat()}"})
            elif vu is not None and vu < as_of_d + timedelta(days=14):
                attention.append({"level": "low", "ref": c["ref"], "what": f"{r['robot']} {t} calibration expires {vu.isoformat()}"})
    for comp, versions in drift.items():
        attention.append({"level": "low", "ref": None, "what": f"robots run {len(versions)} versions of {comp} firmware: {', '.join(sorted(versions))}"})

    for itf in st.of_kind("interface"):
        spec, pinned = itf.get("spec"), itf.get("spec_sha256")
        if not (isinstance(spec, str) and pinned) or itf.get("status") not in ("agreed", "implemented", "verified"):
            continue
        doc = st.get(spec if spec.startswith("document:") else f"document:{spec}")
        if doc is not None and not doc.retired and doc.get("sha256") and doc.get("sha256") != pinned:
            attention.append({"level": "medium", "ref": itf.ref,
                              "what": f"the spec of {itf.get('status')} interface {itf.id} ({doc.ref}) changed since it was agreed"})

    tests = _tests(st)
    for f in tests["failing_latest"]:
        attention.append({"level": "medium", "ref": f["test_run"], "what": f"latest {f['stage']} test of {f['requirement']} failed"})

    decisions = []
    latest = {d.gate: d.event_id for d in st.decisions}
    for d in st.decisions:
        dd = d.to_dict()
        dd["stale"] = None
        if latest[d.gate] == d.event_id:
            try:
                v = verify_decision(st, gates, d.gate, as_of_d, programme=prog, project=slug)
                dd["stale"], dd["now_blocking"] = v["stale"], v["now_blocking"]
            except EttleError:
                pass
        if dd["stale"]:
            attention.append({"level": "high", "ref": f"gate:{d.gate}", "what": f"the go decision on {d.gate} no longer holds: {', '.join(dd['now_blocking'])} now failing"})
        decisions.append(dd)

    problems = st.problems()
    if problems:
        attention.append({"level": "low", "ref": None, "what": f"{len(problems)} data problems (run `ettle doctor`)"})

    attention.sort(key=lambda a: (SEV_ORDER[a["level"]], str(a["ref"])))
    reqs = st.of_kind("requirement")
    return {
        "project": slug,
        "name": cfg.name,
        "as_of": as_of_d.isoformat(),
        "phase": phase,
        "next_gates": [
            {k: g[k] for k in ("gate", "title", "from", "to", "passed", "blocking", "advisory_failing", "waived")}
            | {"missing": {i["id"]: i.get("summary") for i in g["items"] if not i["passed"]}}
            for g in nxt
        ],
        "attention": attention,
        "blocked": blocked,
        "counts": dict(sorted(Counter(o.kind for o in st.objects.values() if not o.retired).items())),
        "hazards": {"open_by_severity": dict(open_by_sev), "total": len(hazards)},
        "requirements": {
            "total": len(reqs),
            "by_status": dict(Counter(str(r.get("status")) for r in reqs)),
        },
        "procurement": proc,
        "fleet": fleet,
        "firmware_drift": drift,
        "tests": tests,
        "decisions": decisions,
        "problems": problems,
        "sources": {k: v.isoformat() for k, v in sorted(st.last_by_source.items())},
        "events": st.events,
    }


def render_markdown(s: dict[str, Any]) -> str:
    out = [f"# {s.get('name') or s['project']}", "", f"Phase **{s['phase']}**, as of {s['as_of']}. Generated by `ettle status`; do not edit.", ""]
    for g in s["next_gates"]:
        mark = "passes" if g["passed"] else "does not pass yet"
        out.append(f"## Next gate: {g['gate']} ({g['from']} -> {g['to']}) {mark}")
        out.append("")
        for item, why in g["missing"].items():
            tag = " (waived)" if item in g["waived"] else (" (advisory)" if item in g["advisory_failing"] else "")
            out.append(f"- `{item}`{tag}: {why}")
        out.append("")
    if s["attention"]:
        out += ["## Needs attention", ""]
        for a in s["attention"]:
            out.append(f"- **{a['level']}** {a['what']}" + (f" (`{a['ref']}`)" if a["ref"] else ""))
        out.append("")
    p = s["procurement"]
    out += ["## Procurement", "", f"{p['open']} parts not yet received. Longest wait: {p['critical_path_days']} days ({p['critical_path_part'] or 'none'}).", ""]
    if s["fleet"]:
        out += ["## Fleet", "", "| robot | status | firmware | calibrations |", "|---|---|---|---|"]
        for r in s["fleet"]:
            fw = ", ".join(f"{k} {v}" for k, v in sorted(r["firmware"].items())) or "-"
            cal = ", ".join(f"{t} {'ok' if c['ok'] else 'NOT OK'}" for t, c in sorted(r["calibrations"].items())) or "none"
            out.append(f"| {r['robot']} | {r['status'] or '-'} | {fw} | {cal} |")
        out.append("")
    out += ["## Counts", "", ", ".join(f"{k}: {v}" for k, v in s["counts"].items()), ""]
    return "\n".join(out)
