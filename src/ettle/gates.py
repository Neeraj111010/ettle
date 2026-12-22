"""Go/no-go gates, checked against recorded evidence.

A gates file lists the project's phases and the gates between them::

    phases: [requirements, build, sim, bench, field, pilot]
    gates:
      - id: field-test
        from: bench
        to: field
        title: Start supervised field testing
        requires:
          - id: safety-case-approved
            say: The safety case for field operation is approved
            waivable: false
            exists: {kind: safety_case, where: {status: approved}}
          - id: no-open-high-hazards
            say: No high or critical hazard is open
            waivable: false
            none: {kind: hazard, where: {severity: [high, critical], status: open}}
          - id: imu-calibrated
            say: Every robot going to the field has an in-date IMU calibration
            each:
              kind: robot
              where: {status: {ne: retired}}
              min: 1
              has: {kind: calibration, via: robot,
                    where: {type: imu, result: pass, valid_until: {gte: $as_of}}}

Item checks (exactly one per item):

* ``exists``: at least ``min`` (default 1) objects match.
* ``none``: no object matches.
* ``all``: every selected object also meets ``require``; ``min`` guards against
  passing on an empty set.
* ``each``: every selected object has at least ``has.min`` linked objects of
  ``has.kind`` whose ``has.via`` field points at it and that meet ``has.where``.
* ``uniform``: every selected object has the same value of ``field``.
* ``projects``: other projects of the workspace meet a condition: a gate of
  theirs passes (or has a go that still holds), or they have reached a phase::

      projects: {select: {role: subsystem}, gate: bench-exit}           # passes now
      projects: {select: [cell-hardware, fleet-ops], gate: bench-exit, need: go}
      projects: {select: "*", phase: [integration, field]}

Any object check can look across projects with ``project`` (a slug, a list of
slugs, ``"*"`` for every project, or ``{role: ...}``); objects are then named
``project/kind:id``::

      none: {kind: hazard, project: "*", where: {severity: [high, critical], status: open}}

Every failing item explains itself: which objects are missing, which are in the
way, and for near misses, which condition each one failed. For ``each``, a near
miss is a linked object that meets the *first* condition of ``has.where`` (put
the type or stage first) but fails a later one.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ettle.errors import EttleError
from ettle.fold import Obj, State
from ettle.model import digest
from ettle.where import describe, failures, first_condition

CHECKS = ("exists", "none", "all", "each", "uniform", "projects")
MAX_LISTED = 25


class GateItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    say: str
    level: Literal["required", "advisory"] = "required"
    waivable: bool = True
    hint: Optional[str] = None
    exists: Optional[dict[str, Any]] = None
    none: Optional[dict[str, Any]] = None
    all: Optional[dict[str, Any]] = None
    each: Optional[dict[str, Any]] = None
    uniform: Optional[dict[str, Any]] = None
    projects: Optional[dict[str, Any]] = None

    @model_validator(mode="after")
    def _one_check(self) -> GateItem:
        present = [c for c in CHECKS if getattr(self, c) is not None]
        if len(present) != 1:
            raise ValueError(f"item {self.id!r} needs exactly one of {CHECKS}, has {present}")
        spec = getattr(self, present[0])
        if present[0] == "projects":
            if "select" not in spec or ("gate" in spec) == ("phase" in spec):
                raise ValueError(f"item {self.id!r}: projects needs select, and one of gate or phase")
            if spec.get("need", "passes") not in ("passes", "go"):
                raise ValueError(f"item {self.id!r}: projects need is passes or go")
            return self
        if "kind" not in spec:
            raise ValueError(f"item {self.id!r}: {present[0]} needs a kind")
        if present[0] == "each" and not isinstance(spec.get("has"), dict):
            raise ValueError(f"item {self.id!r}: each needs has: {{kind, via, where}}")
        if present[0] == "uniform" and "field" not in spec:
            raise ValueError(f"item {self.id!r}: uniform needs a field")
        return self

    @property
    def check(self) -> str:
        return next(c for c in CHECKS if getattr(self, c) is not None)

    @property
    def spec(self) -> dict[str, Any]:
        return getattr(self, self.check)

    @property
    def cross(self) -> bool:
        """Does this item look at other projects?"""
        return self.check == "projects" or "project" in self.spec

    def kinds(self) -> set[str]:
        if self.check == "projects" or "project" in self.spec:
            return set()  # covered by the cross-project part of the digest
        s = {self.spec["kind"]}
        if self.check == "each":
            s.add(self.spec["has"]["kind"])
        return s


class Gate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    title: Optional[str] = None
    from_phase: str = Field(alias="from")
    to_phase: str = Field(alias="to")
    requires: list[GateItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> Gate:
        ids = [i.id for i in self.requires]
        if len(ids) != len(set(ids)):
            raise ValueError(f"gate {self.id!r} has duplicate item ids")
        return self


class GateFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phases: list[str]
    gates: list[Gate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _phases(self) -> GateFile:
        for g in self.gates:
            for p in (g.from_phase, g.to_phase):
                if p not in self.phases:
                    raise ValueError(f"gate {g.id!r} uses unknown phase {p!r}")
        return self

    def get(self, gate_id: str) -> Gate:
        for g in self.gates:
            if g.id == gate_id:
                return g
        raise EttleError("not_found", f"no gate {gate_id!r}", {"gates": [g.id for g in self.gates]})


def load_gates(path: Path) -> GateFile:
    if not path.exists():
        raise EttleError("not_found", f"no gates file at {path}")
    try:
        return GateFile.model_validate(yaml.safe_load(path.read_text()) or {})
    except (ValidationError, yaml.YAMLError) as e:
        raise EttleError("validation_error", f"bad gates file {path}: {e}") from e


# --------------------------------------------------------------------------- phase


def current_phase(gates: GateFile, initial: str, state: State) -> str:
    phase = initial
    for d in state.decisions:
        if d.decision == "go":
            try:
                phase = d.to_phase or gates.get(d.gate).to_phase
            except EttleError:
                continue
    return phase


def next_gates(gates: GateFile, phase: str) -> list[Gate]:
    return [g for g in gates.gates if g.from_phase == phase]


# --------------------------------------------------------------------------- checking


def _select(state: State, spec: dict[str, Any], ctx: dict) -> list[Obj]:
    return [o for o in state.of_kind(spec["kind"]) if not failures(o, spec.get("where"), ctx)]


def _near(state: State, kind: str, where: dict | None, ctx: dict) -> list[dict]:
    out = []
    for o in state.of_kind(kind):
        f = failures(o, where, ctx)
        if f:
            out.append({"ref": o.ref, "why_not": f})
    return out[:MAX_LISTED]


def _points_at(child: Obj, via: str, parent: Obj) -> bool:
    if child.scope != parent.scope:
        return False
    v = child.get(via)
    vals = v if isinstance(v, list) else [v]
    return any(x in (parent.id, parent.ref) for x in vals if isinstance(x, str))


def _active_waiver(state: State, gate: str, item: str, ctx: dict) -> Optional[Obj]:
    w = state.get(f"waiver:{gate}/{item}")
    if w is None or w.retired or w.get("status", "active") != "active":
        return None
    exp = w.get("expires_on")
    if exp and str(exp) < ctx["as_of"].isoformat():
        return None
    return w


def _programme(ctx: dict, item: GateItem):
    prog = ctx.get("programme")
    if prog is None:
        raise EttleError("validation_error", f"item {item.id!r} looks at other projects; it needs the workspace")
    return prog


def _check_projects(item: GateItem, ctx: dict) -> tuple[bool, dict[str, Any], list[dict], list]:
    """The ``projects`` check: other projects' gates or phases."""
    prog = _programme(ctx, item)
    spec = item.spec
    slugs = prog.select(spec["select"], exclude=ctx.get("project"))
    res: dict[str, Any] = {"projects": slugs}
    missing: list[dict] = []
    material: list = []
    for slug in slugs:
        if "phase" in spec:
            want = spec["phase"] if isinstance(spec["phase"], list) else [spec["phase"]]
            phase = prog.phase(slug)
            material.append([slug, phase])
            if phase not in want:
                missing.append({"ref": f"project:{slug}", "what": f"{slug} is in phase {phase}, needs {' or '.join(want)}"})
            continue
        gate_id = spec["gate"]
        r = prog.gate_result(slug, gate_id, ctx["as_of"])
        if r is None:
            missing.append({"ref": f"project:{slug}", "what": f"{slug} has no gate {gate_id}"})
            material.append([slug, gate_id, None])
            continue
        material.append([slug, gate_id, r["passed"], r["evidence_digest"]])
        why = []
        if spec.get("need", "passes") == "go":
            d = prog.latest_decision(slug, gate_id)
            if d is None or d.decision != "go":
                why.append(f"{slug}: no go decision recorded on {gate_id}")
            elif not r["passed"]:
                why.append(f"{slug}: the go on {gate_id} no longer holds")
        elif not r["passed"]:
            why.append(f"{slug}: gate {gate_id} does not pass ({len(r['blocking'])} blocking)")
        if why:
            entry: dict[str, Any] = {"ref": f"project:{slug}", "what": "; ".join(why)}
            near = [{"ref": f"{slug}/{i['id']}",
                     "why_not": [m["what"] for m in i.get("missing", [])][:3] or [i.get("summary", "")]}
                    for i in r["items"] if i["id"] in r["blocking"]]
            if near:
                entry["near_misses"] = near[:MAX_LISTED]
            missing.append(entry)
    passed = not missing and bool(slugs)
    if not slugs:
        res["summary"] = f"no project matches {spec['select']}"
        missing = [{"what": res["summary"]}]
    elif missing:
        what = f"gate {spec['gate']}" if "gate" in spec else "phase"
        res["summary"] = f"{len(missing)} of {len(slugs)} projects do not meet {what}"
    return passed, res, missing, material


def check_item(state: State, item: GateItem, ctx: dict) -> dict[str, Any]:
    res: dict[str, Any] = {"id": item.id, "say": item.say, "level": item.level, "check": item.check}
    if item.check == "projects":
        passed, extra, missing, material = _check_projects(item, ctx)
        res.update(extra)
        res["passed"] = passed
        if passed:
            res.setdefault("summary", "ok")
        else:
            res["missing"] = missing[:MAX_LISTED]
            if item.hint:
                res["hint"] = item.hint
        res["_material"] = material
        return res
    spec, kind, where = item.spec, item.spec["kind"], item.spec.get("where")
    if "project" in spec:
        prog = _programme(ctx, item)
        slugs = prog.select(spec["project"])
        state = prog.merged_state(slugs)
        res["projects"] = slugs
        kinds = {kind} | ({spec["has"]["kind"]} if item.check == "each" else set())
        res["_material"] = sorted([o.ref, o.fields] for o in state.objects.values() if o.kind in kinds and not o.retired)
    missing: list[dict] = []
    if item.check == "exists":
        need = int(spec.get("min", 1))
        found = _select(state, spec, ctx)
        res["found"] = [o.ref for o in found][:MAX_LISTED]
        passed = len(found) >= need
        if not passed:
            res["summary"] = f"need at least {need} {kind} with {describe(where, ctx)}; found {len(found)}"
            missing = [{"what": f"{need - len(found)} more {kind} with {describe(where, ctx)}"}]
            res["near_misses"] = _near(state, kind, where, ctx)
    elif item.check == "none":
        found = _select(state, spec, ctx)
        passed = not found
        if not passed:
            res["summary"] = f"{len(found)} {kind} with {describe(where, ctx)} must be resolved"
            missing = [{"ref": o.ref, "what": f"resolve {o.ref}" + (f" ({o.get('title')})" if o.get("title") else "")} for o in found[:MAX_LISTED]]
    elif item.check == "all":
        sel = _select(state, spec, ctx)
        need = int(spec.get("min", 0))
        bad = [(o, failures(o, spec.get("require"), ctx)) for o in sel]
        bad = [(o, f) for o, f in bad if f]
        passed = not bad and len(sel) >= need
        if bad:
            res["summary"] = f"{len(bad)} of {len(sel)} {kind} do not meet {describe(spec.get('require'), ctx)}"
            missing = [{"ref": o.ref, "what": f"{o.ref}: " + "; ".join(f)} for o, f in bad[:MAX_LISTED]]
        elif not passed:
            res["summary"] = f"need at least {need} {kind} with {describe(where, ctx)}; found {len(sel)}"
            missing = [{"what": res["summary"]}]
    elif item.check == "each":
        has = spec["has"]
        need_parents = int(spec.get("min", 0))
        need_children = int(has.get("min", 1))
        parents = _select(state, spec, ctx)
        children = state.of_kind(has["kind"])
        for p in parents:
            linked = [c for c in children if _points_at(c, has["via"], p)]
            good = [c for c in linked if not failures(c, has.get("where"), ctx)]
            if len(good) < need_children:
                entry = {
                    "ref": p.ref,
                    "what": f"{p.ref} needs {need_children} {has['kind']} with {describe(has.get('where'), ctx)}; has {len(good)}",
                }
                lead = first_condition(has.get("where"))
                near = [{"ref": c.ref, "why_not": failures(c, has.get("where"), ctx)}
                        for c in linked if c not in good and not failures(c, lead, ctx)]
                if near:
                    entry["near_misses"] = near[:MAX_LISTED]
                missing.append(entry)
        passed = not missing and len(parents) >= need_parents
        if missing:
            res["summary"] = f"{len(missing)} of {len(parents)} {kind} lack {has['kind']} with {describe(has.get('where'), ctx)}"
        elif not passed:
            res["summary"] = f"need at least {need_parents} {kind} with {describe(where, ctx)}; found {len(parents)}"
            missing = [{"what": res["summary"]}]
        missing = missing[:MAX_LISTED]
    else:  # uniform
        sel = _select(state, spec, ctx)
        groups: dict[str, list[str]] = defaultdict(list)
        for o in sel:
            groups[str(o.get(spec["field"]))].append(o.ref)
        passed = len(groups) <= 1
        res["values"] = dict(groups)
        if not passed:
            common = max(groups, key=lambda k: len(groups[k]))
            res["summary"] = f"{spec['field']} differs across {kind}: {len(groups)} values"
            missing = [
                {"ref": r, "what": f"{r} has {spec['field']}={v}; most have {common}"}
                for v, refs in groups.items() if v != common for r in refs
            ][:MAX_LISTED]
    res["passed"] = passed
    if passed:
        res.setdefault("summary", "ok")
    else:
        res["missing"] = missing
        if item.hint:
            res["hint"] = item.hint
    return res


def evidence_digest(state: State, gate: Gate) -> str:
    """A digest of every object a gate consulted. Recorded with each decision, so a
    later change to that evidence is visible (``ettle gate verify``)."""
    kinds = set().union(*(i.kinds() for i in gate.requires)) if gate.requires else set()
    material = sorted(
        (o.ref, o.fields) for o in state.objects.values()
        if (o.kind in kinds and not o.retired)
        or (o.kind == "waiver" and str(o.get("gate")) == gate.id)
    )
    return digest([[r, f] for r, f in material], 32)


def check_gate(state: State, gates: GateFile, gate_id: str, as_of: date, phase: str | None = None,
               programme: Any = None, project: str | None = None) -> dict[str, Any]:
    """Check a gate. ``programme`` (an ettle.programme.Programme) is needed only by
    items that look at other projects; ``project`` is the slug being checked."""
    gate = gates.get(gate_id)
    ctx = {"as_of": as_of, "programme": programme, "project": project}
    items = []
    cross: list = []
    for item in gate.requires:
        r = check_item(state, item, ctx)
        if "_material" in r:
            cross.append([item.id, r.pop("_material")])
        r["waivable"] = item.waivable
        if not r["passed"]:
            w = _active_waiver(state, gate.id, item.id, ctx)
            if w is not None and item.waivable:
                r["waived"] = {"by": w.get("by"), "reason": w.get("reason"), "expires_on": w.get("expires_on")}
            elif w is not None:
                r["waiver_ignored"] = "this item cannot be waived"
        items.append(r)
    blocking = [i for i in items if i["level"] == "required" and not i["passed"] and "waived" not in i]
    advisory = [i for i in items if i["level"] == "advisory" and not i["passed"]]
    out = {
        "gate": gate.id,
        "title": gate.title,
        "from": gate.from_phase,
        "to": gate.to_phase,
        "as_of": as_of.isoformat(),
        "passed": not blocking,
        "blocking": [i["id"] for i in blocking],
        "advisory_failing": [i["id"] for i in advisory],
        "waived": [i["id"] for i in items if "waived" in i],
        "items": items,
        "evidence_digest": evidence_digest(state, gate),
    }
    if cross:  # gates that look at other projects also digest what they saw there
        out["evidence_digest"] = digest([out["evidence_digest"], cross], 32)
        out["cross_project"] = True
    if phase is not None:
        out["current_phase"] = phase
        out["applies_now"] = phase == gate.from_phase
    return out


def verify_decision(state: State, gates: GateFile, gate_id: str, as_of: date,
                    programme: Any = None, project: str | None = None) -> dict[str, Any]:
    """Does the latest decision on a gate still hold?

    ``evidence_changed``: the objects the gate consults are not what they were when
    the decision was made (normal as a project moves on). ``stale``: the latest
    decision was a go and the gate would no longer pass today, which needs a person.
    """
    gates.get(gate_id)
    ds = [d for d in state.decisions if d.gate == gate_id]
    if not ds:
        raise EttleError("not_found", f"no decision recorded for gate {gate_id!r}")
    d = ds[-1]
    res = check_gate(state, gates, gate_id, as_of, programme=programme, project=project)
    now = res["evidence_digest"]
    return {
        "gate": gate_id,
        "decision": d.to_dict(),
        "evidence_digest_now": now,
        "evidence_changed": d.evidence_digest is not None and d.evidence_digest != now,
        "still_passes": res["passed"],
        "now_blocking": res["blocking"],
        "stale": d.decision == "go" and not res["passed"],
    }


def render_text(res: dict[str, Any]) -> str:
    mark = "PASS" if res["passed"] else "NOT YET"
    lines = [f"{res['gate']} ({res['from']} -> {res['to']}): {mark}  as of {res['as_of']}"]
    if res.get("title"):
        lines.append(f"  {res['title']}")
    for i in res["items"]:
        if i["passed"]:
            sym = "ok "
        elif "waived" in i:
            sym = "wvd"
        elif i["level"] == "advisory":
            sym = "adv"
        else:
            sym = "NO "
        lines.append(f"  [{sym}] {i['say']}")
        if not i["passed"]:
            lines.append(f"        {i.get('summary', '')}")
            for m in i.get("missing", []):
                lines.append(f"        - {m['what']}")
                for nm in m.get("near_misses", []):
                    lines.append(f"            {nm['ref']}: {'; '.join(nm['why_not'])}")
            for nm in i.get("near_misses", []):
                lines.append(f"        ~ {nm['ref']}: {'; '.join(nm['why_not'])}")
            if "waived" in i:
                w = i["waived"]
                lines.append(f"        waived by {w['by']}: {w['reason']} (expires {w.get('expires_on') or 'never'})")
            if i.get("hint"):
                lines.append(f"        hint: {i['hint']}")
    return "\n".join(lines)
