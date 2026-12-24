"""Connectors for JSON written by other Darg Labs tools, read from files in the
repository. They are the offline and CI form of ``ettle import --format``::

    - {name: cad, type: worldir, path: worldir/*.json, verification: [bench], priority: must}
    - {name: skill-evals, type: graith, path: receipts/*.json, requirements: [REQ-04],
       pass_if: {violation_pct: {lte: 0}, success_pct: {gte: 95}}}
    - {name: shield, type: haud, path: shield-reports/, hazards: {R1: HAZ-01, "*": HAZ-07}}

``path`` is a file, a folder (every ``*.json`` in it) or a glob, relative to the
project folder. For ``graith``, a folder holding ``graith.toml`` is read as a
whole bundle: a ``model`` for the skill and a test run per evaluation receipt. Every other option goes to the importer (see ettle.importers).
A fetch returns everything the files hold, so an object whose file is removed is
retired. These connectors are read-only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ettle import importers
from ettle.connectors.base import Connector, FetchResult, Record
from ettle.errors import EttleError


class _ToolJson(Connector):
    format = "?"

    def files(self) -> list[Path]:
        pat = self.options.get("path")
        if not pat:
            raise EttleError("validation_error", f"source {self.name!r} needs path")
        if any(c in str(pat) for c in "*?["):
            return sorted(p for p in self.project_dir.glob(str(pat)) if p.is_file())
        p = self.path()
        if p.is_dir():
            return sorted(p.glob("*.json"))
        if not p.exists():
            raise EttleError("source_error", f"source {self.name!r}: no file at {p}")
        return [p]

    def fetch(self, watermark: Any = None) -> FetchResult:
        raw = []
        if self.format == "graith" and self.options.get("path") and (self.path() / "graith.toml").is_file():
            folder = self.path()
            rel = folder.relative_to(self.project_dir).as_posix() if folder.is_relative_to(self.project_dir) else str(folder)
            files = {f.relative_to(folder).as_posix(): f.read_text(encoding="utf-8")
                     for f in sorted(folder.rglob("*")) if f.is_file() and f.suffix in (".toml", ".json")}
            return FetchResult(raw=[{"bundle": rel, "files": files}], complete=True)
        for f in self.files():
            data = f.read_bytes()
            raw.append({"path": f.relative_to(self.project_dir).as_posix() if f.is_relative_to(self.project_dir) else str(f),
                        "bytes": data.decode("utf-8")})
        return FetchResult(raw=raw, complete=True)

    def normalize(self, raw: Any) -> list[Record]:
        opts = {k: v for k, v in self.options.items() if k != "path"}
        out: list[Record] = []
        for item in raw:
            if "bundle" in item:
                out += self._bundle(item, opts)
                continue
            try:
                payload = json.loads(item["bytes"])
            except json.JSONDecodeError as e:
                raise EttleError("source_error", f"{item['path']} is not JSON: {e}") from e
            for r in importers.convert(self.format, payload, opts, item["path"], item["bytes"].encode("utf-8")):
                out.append(Record(kind=r["kind"], object_id=r["id"], data=r["fields"], locator=item["path"]))
        return out


    def _bundle(self, item: dict, opts: dict) -> list[Record]:
        """Re-read a graith bundle from the saved raw files (normalize stays pure)."""
        import tempfile
        from pathlib import Path as _P

        from ettle.importers import graith

        with tempfile.TemporaryDirectory() as tmp:
            for rel, text in item["files"].items():
                (_P(tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
                (_P(tmp) / rel).write_text(text, encoding="utf-8")
            recs = graith.bundle(_P(tmp), opts, item["bundle"])
        return [Record(kind=r["kind"], object_id=r["id"], data=r["fields"], locator=item["bundle"]) for r in recs]


class WorldirConnector(_ToolJson):
    type = "worldir"
    format = "worldir"


class GraithConnector(_ToolJson):
    type = "graith"
    format = "graith"


class HaudConnector(_ToolJson):
    type = "haud"
    format = "haud"
