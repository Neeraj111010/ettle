"""Importers for the JSON that other Darg Labs tools write.

An importer is a pure function from a tool's published JSON to ettle records
(``{kind, id, fields, source_uri}``), the same shape ``propose_batch`` takes. It
copies what the tool states and never fills a gap: a value the tool withheld
(an *abstention*) is recorded as withheld, not guessed.

* ``worldir``: ``worldir.cell.v1`` (robot-cell requirements from CAD) and
  ``worldir.dfm.v1`` (design-for-manufacture findings).
* ``graith``: ``graith/0.1`` evaluation receipts of robot skills.
* ``haud``: ``haud/report-0.1`` run reports of the safety shield, as
  ``shield_report`` evidence for the hazards its rules mitigate.

They are used three ways: ``ettle import --format``, the ``propose_import`` MCP
tool (an agent passes on what it read with the tool's own MCP server), and the
``worldir``, ``graith`` and ``haud`` source types, which read committed files in
``ettle sync`` (the offline and CI path).
"""

from __future__ import annotations

from typing import Any

from ettle.errors import EttleError
from ettle.importers import graith, haud, worldir

FORMATS = ("worldir", "graith", "haud")


def detect(payload: Any) -> str | None:
    if isinstance(payload, dict):
        if str(payload.get("schema", "")).startswith("worldir."):
            return "worldir"
        if "graith_receipt" in payload:
            return "graith"
        if "haud_report" in payload:
            return "haud"
    return None


def convert(fmt: str, payload: Any, options: dict[str, Any] | None = None, uri: str | None = None,
            raw: bytes | None = None) -> list[dict[str, Any]]:
    """Records for one tool output. ``uri`` is where the output is kept (a path or URL);
    ``raw`` its bytes, when read from a file, so evidence can carry their sha256."""
    options = dict(options or {})
    if fmt == "auto":
        fmt = detect(payload) or ""
    if fmt == "worldir":
        return worldir.convert(payload, options, uri)
    if fmt == "graith":
        return graith.convert(payload, options, uri, raw)
    if fmt == "haud":
        return haud.convert(payload, options, uri, raw)
    raise EttleError("invalid_args", f"unknown import format {fmt!r}", {"formats": list(FORMATS)})


__all__ = ["FORMATS", "convert", "detect"]
