"""Markdown docs-folder connector.

Every ``*.md`` file becomes a ``document`` object (title from the first heading,
content hash, and any ``kind:id`` references written in the text). Front matter
can declare lifecycle objects too, in three ways:

1. One object per file::

       ---
       kind: safety_case
       id: SC-01
       status: in_review
       ---

2. Several objects::

       ---
       objects:
         - {kind: evidence, id: EV-SIM-03, type: report, supports: [requirement:REQ-02]}
       ---

3. A table in the body, one object per row (handy for hazard logs and
   requirement lists)::

       ---
       table: hazard
       ---
       | id | description | severity | status |
       |----|-------------|----------|--------|
       | HAZ-01 | ... | high | open |
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml

from ettle.connectors.base import (
    Connector,
    FetchResult,
    Record,
    nest,
    norm_header,
    refs_in_text,
    split_cell,
)
from ettle.errors import EttleError
from ettle.model import KIND_NAME_RE, coerce_fields, list_fields

_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.S)
_H1_RE = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.M)
_RESERVED = {"kind", "id", "objects", "table", "table_columns"}


def split_front_matter(text: str) -> tuple[dict[str, Any], str, int]:
    """(front matter, body, line number where the body starts)."""
    m = _FM_RE.match(text)
    if not m:
        return {}, text, 1
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"bad front matter: {e}") from e
    if not isinstance(fm, dict):
        fm = {}
    return fm, text[m.end():], text[: m.end()].count("\n") + 1


def parse_table(body: str) -> list[tuple[int, dict[str, str]]]:
    """The first pipe table in a markdown body: [(line offset, row dict)]."""
    lines = body.splitlines()
    rows: list[tuple[int, dict[str, str]]] = []
    header: list[str] | None = None
    for i, line in enumerate(lines):
        s = line.strip()
        if not s.startswith("|"):
            if header is not None and rows:
                break
            if header is not None:
                header = None
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        rows.append((i, dict(zip(header, cells, strict=False))))
    return rows


class DocsConnector(Connector):
    type = "docs"

    def fetch(self, watermark: Any = None) -> FetchResult:
        root = self.path()
        if not root.is_dir():
            raise EttleError("source_error", f"{self.name}: no folder {root}")
        pattern = self.options.get("glob", "**/*.md")
        files = {}
        for p in sorted(root.glob(pattern)):
            if p.is_file():
                files[p.relative_to(self.project_dir).as_posix() if p.is_relative_to(self.project_dir) else p.as_posix()] = p.read_text(encoding="utf-8")
        return FetchResult(raw=files, complete=True)

    def normalize(self, raw: dict[str, str]) -> list[Record]:
        recs: list[Record] = []
        for path, text in raw.items():
            try:
                fm, body, body_line = split_front_matter(text)
            except ValueError as e:
                recs.append(Record("document", path, {"path": path, "notes": str(e)}, locator=path))
                continue
            h1 = _H1_RE.search(body)
            title = fm.get("title") or (h1.group(1) if h1 else Path(path).stem)
            doc_data = {
                "title": str(title),
                "path": path,
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
                "refs": refs_in_text(body),
            }
            recs.append(Record("document", path, doc_data, locator=path))
            # 1. single object
            if fm.get("kind") and fm.get("id"):
                recs.append(self._obj(fm, path, title))
            # 2. list of objects
            for o in fm.get("objects") or []:
                if isinstance(o, dict) and o.get("kind") and o.get("id"):
                    recs.append(self._obj(o, path, None))
            # 3. table
            tkind = fm.get("table")
            if tkind:
                if not KIND_NAME_RE.match(str(tkind)):
                    continue
                lists = list_fields(tkind)
                colmap = {norm_header(k): v for k, v in (fm.get("table_columns") or {}).items()}
                for off, row in parse_table(body):
                    data: dict[str, Any] = {}
                    for h, v in row.items():
                        key = colmap.get(norm_header(h), norm_header(h))
                        v = v.strip().strip("`")
                        if v in ("", "-", "—"):
                            continue
                        data[key] = split_cell(lists, key, v)
                    oid = data.pop("id", None)
                    if not oid:
                        continue
                    data["doc"] = path
                    recs.append(
                        Record(tkind, str(oid), coerce_fields(tkind, nest(data)), locator=f"{path}:{body_line + off}")
                    )
        return recs

    def _obj(self, o: dict[str, Any], path: str, title: Any) -> Record:
        kind = str(o["kind"])
        data = {k: v for k, v in o.items() if k not in _RESERVED}
        if title and "title" not in data:
            data["title"] = str(title)
        data["doc"] = path
        data = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in data.items()}
        return Record(kind, str(o["id"]), coerce_fields(kind, nest(data)), locator=path)
