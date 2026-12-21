"""The store interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Any

from ettle.model import Event

STREAMS = ("events", "proposals", "audit")


def record_key(stream: str, rec: dict[str, Any]) -> str:
    """The grouping key of a record: one lifecycle object, one proposal, or the audit log."""
    if stream == "events":
        return f"{rec['kind']}:{rec['object_id']}"
    if stream == "proposals":
        return str(rec["id"])
    return "audit"


def sort_records(recs: list[dict]) -> list[dict]:
    return sorted(recs, key=lambda r: (str(r.get("ts", "")), str(r.get("id", ""))))


class Store(ABC):
    backend: str = "?"

    def __init__(self) -> None:
        #: problems found while reading (malformed lines, unreadable records)
        self.problems: list[str] = []

    @abstractmethod
    def read(self, stream: str) -> list[dict[str, Any]]:
        """All records of a stream, sorted by (ts, id)."""

    @abstractmethod
    def append(self, stream: str, records: Iterable[dict[str, Any]]) -> int:
        """Append records; return how many were written."""

    # convenience -------------------------------------------------------------
    def events(self) -> list[Event]:
        out = []
        for r in self.read("events"):
            try:
                out.append(Event.model_validate(r))
            except Exception as e:  # noqa: BLE001
                self.problems.append(f"unreadable event {r.get('id', '?')}: {e}")
        return out

    def append_events(self, events: Iterable[Event]) -> list[Event]:
        evs = [e if e.id else e.with_id() for e in events]
        known = {e.id for e in self.events()}
        new = [e for e in evs if e.id not in known]
        self.append("events", [e.model_dump(mode="json", exclude_none=True) for e in new])
        return new

    def describe(self) -> dict[str, Any]:
        return {"backend": self.backend}
