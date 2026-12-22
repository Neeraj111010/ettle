"""The typed vocabulary of a robotics project.

Two layers:

* ``Event`` is the only thing ever written. The log of events is the truth.
* Lifecycle objects (requirements, interfaces, parts, robots, calibrations,
  hazards, safety cases, test runs, datasets, models, evidence, issues,
  documents, waivers) are what you get by folding the log. Each kind has a pydantic model, so the shape
  is checked and exported as JSON Schema.

Every model allows extra fields: a team can record more than ettle knows about
without a code change. Unknown kinds fold into ``GenericObject``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import date, datetime, timezone
from typing import Annotated, Any, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter

SCHEMA_VERSION = 1


def _utc(d: datetime) -> datetime:
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


UTCDateTime = Annotated[datetime, AfterValidator(_utc)]


def utcnow() -> datetime:
    """Now, in UTC. ``ETTLE_NOW`` (ISO 8601) pins the clock for examples and tests."""
    pinned = os.environ.get("ETTLE_NOW")
    if pinned:
        return _utc(datetime.fromisoformat(pinned.replace("Z", "+00:00")))
    return datetime.now(timezone.utc)


def canonical(obj: Any) -> str:
    """Stable JSON used for hashing: sorted keys, no whitespace, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def digest(obj: Any, n: int = 64) -> str:
    return hashlib.sha256(canonical(obj).encode()).hexdigest()[:n]


# --------------------------------------------------------------------------- events

Op = Literal["upsert", "retire", "decide"]


class Event(BaseModel):
    """One recorded fact. Append-only: never edited, never deleted."""

    model_config = ConfigDict(extra="forbid")

    v: int = SCHEMA_VERSION
    id: str = ""
    ts: UTCDateTime
    project: str
    op: Op
    kind: str
    object_id: str
    data: dict[str, Any] = Field(default_factory=dict)
    source: str = "manual"  # manual | docs | csv | bom | github | proposal | ...
    source_key: Optional[str] = None  # which configured source (its name in project.yaml)
    locator: Optional[str] = None  # file path, URL, or proposal id: where the fact came from
    actor: Optional[str] = None  # a handle or role; never required
    provenance: Optional[dict[str, Any]] = Field(
        None,
        description="For imported facts: where they were read (connector, uri, record_uri, "
        "retrieved_at) and the proposal that brought them in.",
    )

    @property
    def ref(self) -> str:
        return f"{self.kind}:{self.object_id}"

    def with_id(self) -> Event:
        body = self.model_dump(mode="json", exclude={"id"})
        if body.get("provenance") is None:  # ids of events without provenance stay as they were
            body.pop("provenance", None)
        self.id = "ev-" + digest(body, 24)
        return self


# --------------------------------------------------------------------------- refs

REF_RE = re.compile(r"^(?P<kind>[a-z][a-z_]*):(?P<id>.+)$")


#: a reference into another project of the same workspace, e.g. cell-hardware/requirement:CELL-REACH
CROSS_REF_RE = re.compile(r"^(?P<project>[a-z0-9][a-z0-9-]{0,62})/(?P<kind>[a-z][a-z_]*):(?P<id>.+)$")


def split_ref(ref: str) -> tuple[str, str]:
    m = REF_RE.match(ref.strip())
    if not m:
        raise ValueError(f"not a reference: {ref!r} (expected kind:id, e.g. hazard:HAZ-01)")
    return m.group("kind"), m.group("id")


# --------------------------------------------------------------------------- lifecycle kinds


class LifecycleObject(BaseModel):
    """Fields every lifecycle object may carry."""

    model_config = ConfigDict(extra="allow")

    id: str
    title: Optional[str] = None
    owner: Optional[str] = Field(None, description="A role or handle, e.g. 'safety-lead'.")
    refs: list[str] = Field(default_factory=list, description="Other objects, as kind:id.")
    notes: Optional[str] = None
    doc: Optional[str] = Field(None, description="Where the object is written down.")


class Requirement(LifecycleObject):
    """Something the robot or the project must do, and how it will be verified."""

    text: Optional[str] = None
    priority: Optional[Literal["must", "should", "could", "wont"]] = None
    verification: list[Literal["analysis", "inspection", "demo", "sim", "bench", "field"]] = Field(
        default_factory=list
    )
    status: Optional[Literal["draft", "approved", "verified", "dropped"]] = None
    parent: Optional[str] = None


class Interface(LifecycleObject):
    """An interface-control record: what passes between two subsystems, who owns it, and
    how far it has got. ``a`` and ``b`` name the subsystems, usually by project slug."""

    a: Optional[str] = Field(None, description="One side: a subsystem, usually a project slug.")
    b: Optional[str] = Field(None, description="The other side.")
    type: Optional[
        Literal["mechanical", "electrical", "power", "data", "software", "network", "safety", "process", "other"]
    ] = None
    exchanges: list[str] = Field(
        default_factory=list,
        description="What passes across: signals, messages, loads, fixings, e.g. 'ROS 2 topic /cell/state'.",
    )
    spec: Optional[str] = Field(None, description="Where the interface is specified: a document ref or a URL.")
    spec_sha256: Optional[str] = Field(
        None, description="The spec document's sha256 when the interface was agreed; a later change is flagged."
    )
    version: Optional[str] = None
    status: Optional[
        Literal["draft", "proposed", "agreed", "implemented", "verified", "changed", "superseded", "retired"]
    ] = None
    requirements: list[str] = Field(default_factory=list)
    verified_by: list[str] = Field(
        default_factory=list,
        description="Test runs or evidence, as kind:id, or project/kind:id in another project.",
    )


class Part(LifecycleObject):
    """One line of the hardware bill of materials, with its procurement state."""

    description: Optional[str] = None
    qty: Optional[int] = None
    supplier: Optional[str] = None
    lead_time_days: Optional[int] = None
    status: Optional[
        Literal["not_ordered", "quoted", "ordered", "shipped", "received", "cancelled"]
    ] = None
    ordered_on: Optional[date] = None
    eta: Optional[date] = None
    needed_by: Optional[date] = None
    critical: bool = False
    unit_cost: Optional[float] = None
    currency: Optional[str] = None


class Robot(LifecycleObject):
    """One physical unit, with the firmware it runs."""

    serial: Optional[str] = None
    platform: Optional[str] = None
    hw_revision: Optional[str] = None
    firmware: dict[str, str] = Field(
        default_factory=dict, description="Component name to version, e.g. {main: 1.4.2}."
    )
    status: Optional[Literal["in_build", "bench", "field", "maintenance", "retired"]] = None
    site: Optional[str] = None


class Calibration(LifecycleObject):
    """A calibration of one sensor or subsystem on one robot."""

    robot: Optional[str] = None
    type: Optional[str] = Field(None, description="e.g. imu, camera_intrinsics, lidar_extrinsics")
    performed_on: Optional[date] = None
    valid_until: Optional[date] = None
    result: Optional[Literal["pass", "fail"]] = None
    artifact: Optional[str] = None
    firmware: Optional[str] = None


class FirmwareRelease(LifecycleObject):
    """A firmware build that robots may run."""

    component: Optional[str] = None
    version: Optional[str] = None
    released_on: Optional[date] = None
    artifact: Optional[str] = None
    sha256: Optional[str] = None
    status: Optional[Literal["candidate", "released", "withdrawn"]] = None


class Hazard(LifecycleObject):
    """An entry in the hazard log."""

    description: Optional[str] = None
    severity: Optional[Literal["low", "medium", "high", "critical"]] = None
    likelihood: Optional[Literal["rare", "unlikely", "possible", "likely"]] = None
    mitigation: Optional[str] = None
    status: Optional[Literal["open", "mitigated", "accepted", "closed"]] = None
    mitigated_by: list[str] = Field(default_factory=list)


class SafetyCase(LifecycleObject):
    """The argument that the robot is safe enough for a stated scope."""

    scope: Optional[str] = None
    version: Optional[str] = None
    status: Optional[Literal["draft", "in_review", "approved", "rejected", "superseded"]] = None
    approved_by: Optional[str] = None
    approved_on: Optional[date] = None
    hazards: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class TestRun(LifecycleObject):
    """One test in simulation, on the bench or in the field."""

    __test__ = False  # not a pytest class

    stage: Optional[Literal["sim", "bench", "field"]] = None
    requirements: list[str] = Field(default_factory=list)
    robot: Optional[str] = None
    result: Optional[Literal["pass", "fail", "inconclusive"]] = None
    run_on: Optional[date] = None
    evidence: list[str] = Field(default_factory=list, description="URIs of logs, reports, videos.")
    environment: Optional[str] = Field(None, description="Sim scenario, rig or site.")
    dataset: Optional[str] = None
    model: Optional[str] = None
    firmware: Optional[str] = None


class Dataset(LifecycleObject):
    """A versioned dataset."""

    version: Optional[str] = None
    uri: Optional[str] = None
    sha256: Optional[str] = None
    licence: Optional[str] = None
    collected_on: Optional[date] = None
    robots: list[str] = Field(default_factory=list)
    status: Optional[Literal["collecting", "frozen", "retired"]] = None


class MLModel(LifecycleObject):
    """A versioned learned model (perception, policy, planner)."""

    version: Optional[str] = None
    uri: Optional[str] = None
    sha256: Optional[str] = None
    datasets: list[str] = Field(default_factory=list)
    metrics: dict[str, float] = Field(default_factory=dict)
    status: Optional[Literal["candidate", "approved", "deployed", "retired"]] = None


class Evidence(LifecycleObject):
    """A piece of evidence: a report, log, video, sign-off or shield report."""

    type: Optional[str] = Field(None, description="report, log, video, review, shield_report, ...")
    uri: Optional[str] = None
    sha256: Optional[str] = None
    supports: list[str] = Field(default_factory=list, description="What it is evidence for.")
    recorded_on: Optional[date] = None


class Issue(LifecycleObject):
    """An issue or pull request from a tracker."""

    repo: Optional[str] = None
    number: Optional[int] = None
    state: Optional[Literal["open", "closed"]] = None
    labels: list[str] = Field(default_factory=list)
    url: Optional[str] = None
    blocked: bool = False
    pull_request: bool = False
    updated_at: Optional[str] = None


class Document(LifecycleObject):
    """A document in a docs folder."""

    path: Optional[str] = None
    sha256: Optional[str] = None


class Waiver(LifecycleObject):
    """A recorded, named, reasoned exception to one gate item. Id is gate/item."""

    gate: Optional[str] = None
    item: Optional[str] = None
    reason: Optional[str] = None
    by: Optional[str] = None
    expires_on: Optional[date] = None
    status: Optional[Literal["active", "revoked"]] = "active"


class GenericObject(LifecycleObject):
    """Any kind ettle does not know about."""


KINDS: dict[str, type[LifecycleObject]] = {
    "requirement": Requirement,
    "interface": Interface,
    "part": Part,
    "robot": Robot,
    "calibration": Calibration,
    "firmware_release": FirmwareRelease,
    "hazard": Hazard,
    "safety_case": SafetyCase,
    "test_run": TestRun,
    "dataset": Dataset,
    "model": MLModel,
    "evidence": Evidence,
    "issue": Issue,
    "document": Document,
    "waiver": Waiver,
}

KIND_NAME_RE = re.compile(r"^[a-z][a-z_]{1,40}$")


def model_for(kind: str) -> type[LifecycleObject]:
    return KINDS.get(kind, GenericObject)


def list_fields(kind: str) -> set[str]:
    """Names of fields declared as lists on a kind (used to split CSV/table cells)."""
    out = set()
    for name, f in model_for(kind).model_fields.items():
        if getattr(f.annotation, "__origin__", None) is list:
            out.add(name)
    return out


_ADAPTERS: dict[tuple[str, str], TypeAdapter] = {}


def coerce_fields(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    """Coerce raw values (strings from CSV, YAML scalars) to each field's declared type,
    then back to JSON-ready values. Values that do not coerce are kept as they are, and
    show up later as validation problems rather than being dropped."""
    fields = model_for(kind).model_fields
    out: dict[str, Any] = {}
    for k, v in data.items():
        f = fields.get(k)
        if f is None or v is None:
            out[k] = v
            continue
        key = (kind, k)
        if key not in _ADAPTERS:
            _ADAPTERS[key] = TypeAdapter(f.annotation)
        ta = _ADAPTERS[key]
        try:
            out[k] = ta.dump_python(ta.validate_python(v), mode="json")
        except Exception:  # noqa: BLE001 - kept raw, reported by validate()
            out[k] = v
    return out


def validate_object(kind: str, object_id: str, fields: dict[str, Any]) -> list[str]:
    """Return human-readable validation problems (empty when valid)."""
    try:
        model_for(kind).model_validate({**fields, "id": object_id})
    except Exception as e:  # pydantic.ValidationError
        errs = getattr(e, "errors", None)
        if callable(errs):
            return [
                f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()
            ]
        return [str(e)]
    return []


def json_schemas() -> dict[str, dict]:
    """JSON Schema for the event and every lifecycle kind."""
    out = {"event": Event.model_json_schema()}
    for k, m in KINDS.items():
        out[k] = m.model_json_schema()
    return out
