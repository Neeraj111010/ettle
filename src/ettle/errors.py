"""Errors with stable codes and exit codes.

The JSON envelope and the codes follow the same contract as grite's CLI, so a
script or an agent that drives both sees one shape:

    {"schema_version": 1, "ok": true,  "data": {...}}
    {"schema_version": 1, "ok": false, "error": {"code": "...", "message": "...", "details": {...}}}
"""

from __future__ import annotations

import json
from typing import Any

ENVELOPE_VERSION = 1

#: code -> process exit code. Codes are stable: do not rename them.
EXIT_CODES = {
    "invalid_args": 2,
    "not_found": 3,
    "conflict": 4,
    "policy_denied": 4,
    "environment": 5,
    "validation_error": 1,
    "source_error": 1,
    "io_error": 1,
    "internal_error": 1,
}

#: exit code for `ettle gate check --exit-code` when a gate does not pass.
GATE_NOT_PASSED_EXIT = 7


class EttleError(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code if code in EXIT_CODES else "internal_error"
        self.message = message
        self.details = details or {}

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.code]

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}


def ok(data: Any) -> str:
    return json.dumps(
        {"schema_version": ENVELOPE_VERSION, "ok": True, "data": data},
        sort_keys=True,
        indent=2,
        ensure_ascii=False,
        default=str,
    )


def fail(err: EttleError) -> str:
    return json.dumps(
        {"schema_version": ENVELOPE_VERSION, "ok": False, "error": err.to_dict()},
        sort_keys=True,
        indent=2,
        ensure_ascii=False,
        default=str,
    )
