"""The programme: every project of a workspace, seen together.

A robotics programme is several projects (subsystems such as the cell hardware,
a robot skill and fleet operations, plus the integration work that joins them).
This module lets a gate in one project look at others, and rolls every project
up into one view (``ettle status --all``, the ``programme_status`` MCP tool).

Projects say what they are with ``role`` in ``project.yaml`` (for example
``subsystem`` or ``integration``); gates select projects by slug, by role or
all at once. Cross-project references are written ``project/kind:id``.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from ettle.errors import EttleError
from ettle.fold import Decision, Obj, State, _refs_of, fold
from ettle.gates import GateFile, check_gate, current_phase, load_gates
from ettle.model import CROSS_REF_RE
from ettle.workspace import Workspace


class Programme:
    """Lazy, cached access to every project of a workspace, for one check or one roll-up."""

    def __init__(self, ws: Workspace):
        self.ws = ws
        self._states: dict[str, State] = {}
        self._gates: dict[str, GateFile] = {}
        self._results: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._active: set[tuple[str, str]] = set()

    def slugs(self) -> list[str]:
        return self.ws.project_slugs()

    def role(self, slug: str) -> str | None:
        return getattr(self.ws.project(slug), "role", None)

    def state(self, slug: str) -> State:
        if slug not in self._states:
            self._states[slug] = fold(self.ws.store(slug).events())
        return self._states[slug]

    def gates(self, slug: str) -> GateFile:
        if slug not in self._gates:
            self._gates[slug] = load_gates(self.ws.project_dir(slug) / self.ws.project(slug).gates)
        return self._gates[slug]

    def phase(self, slug: str) -> str:
        return current_phase(self.gates(slug), self.ws.project(slug).phase, self.state(slug))

    def select(self, sel: Any, exclude: str | None = None) -> list[str]:
        """Project slugs for a selector: a slug, a list, "*" (all), or {role: ...}."""
        known = self.slugs()
        if sel == "*":
            out = known
        elif isinstance(sel, str):
            out = [sel]
        elif isinstance(sel, list):
            out = [str(s) for s in sel]
        elif isinstance(sel, dict) and "role" in sel:
            roles = sel["role"] if isinstance(sel["role"], list) else [sel["role"]]
            out = [s for s in known if self.role(s) in roles]
        else:
            raise EttleError("validation_error", f"bad project selector {sel!r}: use a slug, a list, \"*\" or {{role: ...}}")
        unknown = [s for s in out if s not in known]
        if unknown:
            raise EttleError("not_found", f"no project {', '.join(unknown)} in this workspace", {"projects": known})
        return [s for s in out if s != exclude]

    def merged_state(self, slugs: list[str]) -> State:
        """One state holding the objects of several projects, each scoped to its project."""
        st = State()
        for slug in slugs:
            for o in self.state(slug).objects.values():
                c = Obj(kind=o.kind, id=o.id, fields=o.fields, retired=o.retired, created=o.created,
                        updated=o.updated, sources=o.sources, creator=o.creator, scope=slug)
                st.objects[c.ref] = c
        return st

    def gate_result(self, slug: str, gate_id: str, as_of: date) -> dict[str, Any] | None:
        key = (slug, gate_id, as_of.isoformat())
        if key in self._results:
            return self._results[key]
        try:
            self.gates(slug).get(gate_id)
        except EttleError:
            return None
        if (slug, gate_id) in self._active:  # a cycle: gate A needs gate B needs gate A
            return {"passed": False, "blocking": ["cycle"], "evidence_digest": None,
                    "items": [{"id": "cycle", "summary": f"{slug}/{gate_id} depends on itself through other projects"}]}
        self._active.add((slug, gate_id))
        try:
            r = check_gate(self.state(slug), self.gates(slug), gate_id, as_of, self.phase(slug),
                           programme=self, project=slug)
        finally:
            self._active.discard((slug, gate_id))
        self._results[key] = r
        return r

    def latest_decision(self, slug: str, gate_id: str) -> Decision | None:
        ds = [d for d in self.state(slug).decisions if d.gate == gate_id]
        return ds[-1] if ds else None

    def dependencies(self, slug: str) -> tuple[list[str], list[str]]:
        """(projects this one depends on, names in depends_on that are not projects).
        Dependencies are ``depends_on`` in project.yaml plus every project its gates look at."""
        known = set(self.slugs())
        declared = list(self.ws.project(slug).depends_on)
        deps = {d for d in declared if d in known}
        for g in self.gates(slug).gates:
            for i in g.requires:
                if i.cross:
                    try:
                        deps |= set(self.select(i.spec.get("select", i.spec.get("project")), exclude=slug))
                    except EttleError:
                        pass  # reported by the gate check itself
        return sorted(deps - {slug}), sorted(d for d in declared if d not in known)

    def dependency_cycles(self) -> list[list[str]]:
        """Every cycle of project dependencies, each as a path that returns to its start."""
        graph = {s: self.dependencies(s)[0] for s in self.slugs()}
        cycles: list[list[str]] = []
        seen: set[tuple[str, ...]] = set()

        def walk(node: str, path: list[str]) -> None:
            for nxt in graph.get(node, []):
                if nxt in path:
                    cyc = path[path.index(nxt):]
                    key = tuple(sorted(cyc))
                    if key not in seen:
                        seen.add(key)
                        cycles.append(cyc + [nxt])
                elif len(path) < len(graph):
                    walk(nxt, path + [nxt])

        for s in sorted(graph):
            walk(s, [s])
        return cycles

    def cross_ref_problems(self, slug: str) -> list[dict[str, Any]]:
        """References from one project into others that point nowhere."""
        out = []
        known = set(self.slugs())
        for o in sorted(self.state(slug).objects.values(), key=lambda o: o.ref):
            if o.retired:
                continue
            for r in _refs_of(o, cross=True):
                m = CROSS_REF_RE.match(r)
                assert m is not None
                target = None
                if m.group("project") in known:
                    target = self.state(m.group("project")).get(f"{m.group('kind')}:{m.group('id')}")
                if target is None or target.retired:
                    out.append({"ref": o.ref, "problem": "dangling_ref", "detail": r})
        return out


def _interfaces(prog: Programme, slugs: list[str]) -> dict[str, Any]:
    items = []
    for slug in slugs:
        for o in prog.state(slug).of_kind("interface"):
            items.append({
                "ref": f"{slug}/{o.ref}", "project": slug, "title": o.get("title"), "a": o.get("a"), "b": o.get("b"),
                "type": o.get("type"), "status": o.get("status"), "owner": o.get("owner"),
                "exchanges": o.get("exchanges") or [],
            })
    by_status = Counter(str(i["status"]) for i in items)
    return {
        "total": len(items),
        "by_status": dict(sorted(by_status.items())),
        "not_verified": [i for i in items if i["status"] != "verified"],
        "all": items,
    }


SEV = {"high": 0, "medium": 1, "low": 2}


def programme_status(ws: Workspace, as_of: Any = None, limit: int = 50) -> dict[str, Any]:
    """Every project at once: phase, next gate, what blocks it, what needs attention,
    the interfaces between subsystems, and which gates depend on other projects.
    The per-project parts are the same as ``ettle status <project>``; the merged
    attention list is sorted by severity and cut at ``limit``."""
    from ettle.snapshot import build_snapshot, resolve_as_of

    prog = Programme(ws)
    slugs = prog.slugs()
    projects, attention, cross = [], [], []
    dates = []
    for slug in slugs:
        d = resolve_as_of(ws, slug, as_of)
        dates.append(d)
        snap = build_snapshot(ws, slug, d, state=prog.state(slug), programme=prog)
        cfg = ws.project(slug)
        open_props = sum(1 for _ in _open_proposals(ws, slug))
        projects.append({
            "project": slug, "name": cfg.name, "role": getattr(cfg, "role", None), "phase": snap["phase"],
            "as_of": snap["as_of"],
            "next_gates": [{k: g[k] for k in ("gate", "to", "passed", "blocking")} for g in snap["next_gates"]],
            "attention": Counter(a["level"] for a in snap["attention"]),
            "open_proposals": open_props,
            "depends_on": prog.dependencies(slug)[0],
            "critical_path": {k: snap["procurement"][k] for k in ("critical_path_part", "critical_path_days")}
            | {"late_parts": len(snap["procurement"]["late"])},
            "stale_decisions": [d["gate"] for d in snap["decisions"] if d.get("stale")],
            "counts": snap["counts"],
        })
        for a in snap["attention"]:
            attention.append({**a, "project": slug, "ref": f"{slug}/{a['ref']}" if a["ref"] else None})
        for g in prog.gates(slug).gates:
            deps = sorted({s for i in g.requires if i.cross
                           for s in prog.select(i.spec.get("select", i.spec.get("project")), exclude=slug)})
            if deps:
                r = prog.gate_result(slug, g.id, d)
                assert r is not None
                cross.append({"project": slug, "gate": g.id, "from": g.from_phase, "to": g.to_phase,
                              "depends_on": deps, "passed": r["passed"], "blocking": r["blocking"]})
    for p in projects:
        p["attention"] = dict(sorted(p["attention"].items()))
    attention.sort(key=lambda a: (SEV[a["level"]], a["project"], str(a["ref"])))
    limit = max(1, int(limit))
    return {
        "programme": ws.config.name,
        "as_of": max(dates).isoformat() if dates else None,
        "projects": projects,
        "interfaces": _interfaces(prog, slugs),
        "cross_project_gates": cross,
        "attention": attention[:limit],
        "attention_total": len(attention),
    }


def _open_proposals(ws: Workspace, slug: str):
    from ettle.policy import list_proposals

    return list_proposals(ws, slug, "open")


def render_programme(s: dict[str, Any]) -> str:
    out = [f"# {s.get('programme') or 'Programme'}", "",
           f"{len(s['projects'])} project{'s' if len(s['projects']) != 1 else ''}, as of {s['as_of']}. Generated by `ettle status --all`; do not edit.", "",
           "| project | role | phase | next gate | passes | blocking | high | proposals |", "|---|---|---|---|---|---|---|---|"]
    for p in s["projects"]:
        gates = p["next_gates"] or [{"gate": "-", "passed": None, "blocking": []}]
        for i, g in enumerate(gates):
            first = i == 0
            out.append("| " + " | ".join([
                p["project"] if first else "", (p["role"] or "-") if first else "", p["phase"] if first else "",
                g["gate"], {True: "yes", False: "no", None: "-"}[g["passed"]], ", ".join(g["blocking"]) or "-",
                str(p["attention"].get("high", 0)) if first else "", str(p["open_proposals"]) if first else "",
            ]) + " |")
    out.append("")
    if s["cross_project_gates"]:
        out += ["## Gates that span projects", ""]
        for c in s["cross_project_gates"]:
            mark = "passes" if c["passed"] else "does not pass: " + ", ".join(c["blocking"])
            out.append(f"- `{c['project']}` {c['gate']} ({c['from']} -> {c['to']}), depends on {', '.join(c['depends_on'])}: {mark}")
        out.append("")
    i = s["interfaces"]
    out += ["## Interfaces", "", f"{i['total']} interfaces: " + (", ".join(f"{k} {v}" for k, v in i["by_status"].items()) or "none"), ""]
    for x in i["all"]:
        out.append(f"- `{x['ref']}` {x['a']} <-> {x['b']} ({x['type'] or '-'}, {x['status'] or 'no status'}, owner {x['owner'] or '-'}): {x['title'] or ''}")
    out.append("")
    if s["attention"]:
        shown = len(s["attention"])
        more = f" (first {shown} of {s['attention_total']})" if s["attention_total"] > shown else ""
        out += [f"## Needs attention{more}", ""]
        for a in s["attention"]:
            out.append(f"- **{a['level']}** `{a['project']}` {a['what']}" + (f" (`{a['ref']}`)" if a["ref"] else ""))
        out.append("")
    return "\n".join(out)
