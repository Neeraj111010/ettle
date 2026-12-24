"""The connector contract.

A connector reads one source and returns lifecycle records. Rules:

* **Read-only.** A connector never writes to its source.
* ``fetch()`` does the I/O and returns raw payloads; ``normalize()`` is pure and
  turns raw payloads into records, so it can be re-run over stored raw data.
* Object ids come from the source (a part number, an issue number, a hazard id),
  never from randomness, so a re-sync recognises what it has already seen.
* ``complete`` says whether a fetch returns everything the source holds. If it
  does, objects that disappear from the source are retired; if not (incremental
  APIs), nothing is retired.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ettle.model import KINDS


@dataclass
class Record:
    kind: str
    object_id: str
    data: dict[str, Any]
    locator: str | None = None
    ts: datetime | None = None  # source-authoritative time, if the source has one


@dataclass
class FetchResult:
    raw: Any
    complete: bool = True
    watermark: Any = None
    records: list[Record] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class Connector(ABC):
    type: str = "?"

    def __init__(self, name: str, options: dict[str, Any], project_dir: Path):
        self.name = name
        self.options = options
        self.project_dir = project_dir

    def path(self, key: str = "path") -> Path:
        p = self.options.get(key)
        if not p:
            from ettle.errors import EttleError

            raise EttleError("validation_error", f"source {self.name!r} needs {key}")
        return (self.project_dir / p).resolve()

    @abstractmethod
    def fetch(self, watermark: Any = None) -> FetchResult: ...

    @abstractmethod
    def normalize(self, raw: Any) -> list[Record]: ...

    def normalize_with_warnings(self, raw: Any) -> tuple[list[Record], list[str]]:
        return self.normalize(raw), []

    def run(self, watermark: Any = None) -> FetchResult:
        res = self.fetch(watermark)
        res.records, warnings = self.normalize_with_warnings(res.raw)
        res.warnings.extend(warnings)
        return res


_KIND_ALT = "|".join(sorted(KINDS, key=len, reverse=True))
#: an explicit reference in free text, e.g. "blocked on hazard:HAZ-04"
TEXT_REF_RE = re.compile(r"(?<![\w/])(" + _KIND_ALT + r"):([A-Za-z0-9][A-Za-z0-9._/#-]*[A-Za-z0-9])")


def refs_in_text(text: str | None) -> list[str]:
    if not text:
        return []
    seen: list[str] = []
    for m in TEXT_REF_RE.finditer(text):
        r = f"{m.group(1)}:{m.group(2)}"
        if r not in seen:
            seen.append(r)
    return seen


def norm_header(h: str) -> str:
    h = re.sub(r"\(.*?\)", lambda m: "_" + m.group(0)[1:-1], h.strip().lower())
    return re.sub(r"[^a-z0-9.]+", "_", h).strip("_")


def split_cell(kind_lists: set[str], key: str, value: str) -> Any:
    if key in kind_lists:
        return [x.strip() for x in re.split(r"[;,]", value) if x.strip()]
    return value


def nest(data: dict[str, Any]) -> dict[str, Any]:
    """Turn dotted keys (firmware.main) into nested dicts."""
    out: dict[str, Any] = {}
    for k, v in data.items():
        if "." in k:
            head, tail = k.split(".", 1)
            out.setdefault(head, {})
            if isinstance(out[head], dict):
                out[head][tail] = v
        else:
            out[k] = v
    return out
