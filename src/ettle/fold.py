"""Fold the event log into current state.

Semantics, chosen so that every clone folds the same log to the same state:

* events apply in ``(ts, id)`` order, never file order;
* ``upsert`` merges fields, last writer wins per field; a field set to ``null``
  is removed;
* ``retire`` hides an object (a later ``upsert`` brings it back);
* ``decide`` records a gate decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ettle.model import CROSS_REF_RE, Event, validate_object


@dataclass
class Obj:
    kind: str
    id: str
    fields: dict[str, Any] = field(default_factory=dict)
    retired: bool = False
    created: datetime | None = None
    updated: datetime | None = None
    sources: list[str] = field(default_factory=list)
    creator: str | None = None  # source_key (or source) of the first event
    event_ids: list[str] = field(default_factory=list)
    #: where imported fields came from (one entry per distinct import)
    provenance: list[dict[str, Any]] = field(default_factory=list)
    #: the project an object belongs to, set only when a gate looks across projects
    scope: str | None = None

    @property
    def ref(self) -> str:
        return f"{self.scope}/{self.kind}:{self.id}" if self.scope else f"{self.kind}:{self.id}"

    def get(self, path: str, default: Any = None) -> Any:
        if path == "id":
            return self.id
        cur: Any = self.fields
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur

    def to_dict(self, history: bool = False) -> dict[str, Any]:
        d = {
            "ref": self.ref,
            "kind": self.kind,
            "id": self.id,
            "fields": self.fields,
            "retired": self.retired,
            "created": self.created.isoformat() if self.created else None,
            "updated": self.updated.isoformat() if self.updated else None,
            "sources": self.sources,
        }
        if self.provenance:
            d["provenance"] = self.provenance
        if self.scope:
            d["project"] = self.scope
        if history:
            d["event_ids"] = self.event_ids
        return d


@dataclass
class Decision:
    gate: str
    decision: str  # go | no_go
    ts: datetime
    by: str | None
    reason: str | None
    evidence_digest: str | None
    event_id: str
    from_phase: str | None = None
    to_phase: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate": self.gate,
            "decision": self.decision,
            "ts": self.ts.isoformat(),
            "by": self.by,
            "reason": self.reason,
            "evidence_digest": self.evidence_digest,
            "event_id": self.event_id,
            "from": self.from_phase,
            "to": self.to_phase,
        }


@dataclass
class State:
    objects: dict[str, Obj] = field(default_factory=dict)  # ref -> Obj
    decisions: list[Decision] = field(default_factory=list)
    last_by_source: dict[str, datetime] = field(default_factory=dict)
    #: (source_key, ref) -> merged fields that source contributed (for change detection)
    contributed: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    events: int = 0

    def of_kind(self, kind: str, include_retired: bool = False) -> list[Obj]:
        return sorted(
            (o for o in self.objects.values() if o.kind == kind and (include_retired or not o.retired)),
            key=lambda o: o.id,
        )

    def get(self, ref: str) -> Obj | None:
        return self.objects.get(ref)

    def problems(self) -> list[dict[str, Any]]:
        """Validation errors and references that point nowhere."""
        out = []
        for o in sorted(self.objects.values(), key=lambda o: o.ref):
            if o.retired:
                continue
            for msg in validate_object(o.kind, o.id, o.fields):
                out.append({"ref": o.ref, "problem": "invalid", "detail": msg})
            for r in _refs_of(o):
                if r not in self.objects or self.objects[r].retired:
                    out.append({"ref": o.ref, "problem": "dangling_ref", "detail": r})
        return out


#: fields that hold references to other objects, per kind: field -> target kind
REF_FIELDS: dict[str, dict[str, str]] = {
    "calibration": {"robot": "robot"},
    "test_run": {"requirements": "requirement", "robot": "robot", "dataset": "dataset", "model": "model"},
    "safety_case": {"hazards": "hazard", "evidence": "evidence"},
    "hazard": {"mitigated_by": "*"},
    "model": {"datasets": "dataset"},
    "dataset": {"robots": "robot"},
    "evidence": {"supports": "*"},
    "requirement": {"parent": "requirement"},
    "interface": {"requirements": "requirement", "verified_by": "*", "spec": "*"},
}


def _as_ref(value: str, target: str) -> str | None:
    if ":" in value and value.split(":", 1)[0].isidentifier() and value.split(":", 1)[0].islower():
        return value
    if target == "*":
        return None  # free-form: only explicit kind:id values are checked
    return f"{target}:{value}"


def _refs_of(o: Obj, cross: bool = False) -> list[str]:
    """References an object makes. Local ones by default; with ``cross``, only the
    references into other projects (``project/kind:id``)."""
    out = []
    for r in o.fields.get("refs", []) or []:
        if isinstance(r, str) and ":" in r and bool(CROSS_REF_RE.match(r)) == cross:
            out.append(r)
    for fname, target in REF_FIELDS.get(o.kind, {}).items():
        v = o.fields.get(fname)
        vals = v if isinstance(v, list) else ([v] if v else [])
        for x in vals:
            if not isinstance(x, str) or x.startswith(("http://", "https://", "file:")):
                continue
            if CROSS_REF_RE.match(x):
                if cross:
                    out.append(x)
                continue
            if not cross:
                r = _as_ref(x, target)
                if r:
                    out.append(r)
    return out


def fold(events: list[Event]) -> State:
    st = State()
    for e in sorted(events, key=lambda e: (e.ts, e.id)):
        st.events += 1
        sk = e.source_key or e.source
        prev = st.last_by_source.get(sk)
        if prev is None or e.ts > prev:
            st.last_by_source[sk] = e.ts
        if e.op == "decide":
            st.decisions.append(
                Decision(
                    gate=e.object_id,
                    decision=str(e.data.get("decision")),
                    ts=e.ts,
                    by=e.actor,
                    reason=e.data.get("reason"),
                    evidence_digest=e.data.get("evidence_digest"),
                    event_id=e.id,
                    from_phase=e.data.get("from"),
                    to_phase=e.data.get("to"),
                )
            )
            continue
        ref = e.ref
        o = st.objects.get(ref)
        if o is None:
            o = Obj(kind=e.kind, id=e.object_id, created=e.ts, creator=sk)
            st.objects[ref] = o
        o.updated = e.ts
        o.event_ids.append(e.id)
        if sk not in o.sources:
            o.sources.append(sk)
        if e.provenance:
            prov = {k: v for k, v in e.provenance.items() if k != "proposal"}
            if prov not in [{k: v for k, v in p.items() if k != "proposal"} for p in o.provenance]:
                o.provenance.append(dict(e.provenance))
        if e.op == "retire":
            o.retired = True
            st.contributed.pop((sk, ref), None)
            continue
        o.retired = False
        contrib = st.contributed.setdefault((sk, ref), {})
        for k, v in e.data.items():
            if v is None:
                o.fields.pop(k, None)
                contrib.pop(k, None)
            else:
                o.fields[k] = v
                contrib[k] = v
    return st
