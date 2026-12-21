"""grite backend: ettle records inside grite's write-ahead log.

Mapping (in the style of other grite-based tools):

* one grite issue per record group, labelled
  ``ettle:project:<slug>``, ``ettle:stream:<events|proposals|audit>`` and
  ``ettle:key:<12-hex digest of the key>``. Its title is the readable key, so
  ``grite issue list --label ettle:stream:events`` shows the project's objects.
* one grite comment per ettle record, holding the record as JSON in an
  ``ettle-record`` fenced block. The issue body holds the first record.
* a lifecycle object that is retired has its grite issue closed.

ettle never parses grite's storage directly: it shells out to the ``grite`` CLI
(``--json --no-daemon``) and reads everything with one ``grite export``.
Set ``ETTLE_GRITE`` to point at a specific binary.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ettle.errors import EttleError
from ettle.model import digest
from ettle.store.base import Store, record_key, sort_records

FENCE = "ettle-record"
_BLOCK_RE = re.compile(r"```" + FENCE + r"\n(.*?)\n```", re.S)


def grite_bin() -> str:
    b = os.environ.get("ETTLE_GRITE") or shutil.which("grite")
    if not b:
        raise EttleError(
            "environment",
            "grite is not installed or not on PATH",
            {"hint": "see https://github.com/tokenshore/grite, or set ETTLE_GRITE"},
        )
    return b


def run_grite(root: Path, *args: str) -> Any:
    cmd = [grite_bin(), *args, "--json", "--no-daemon"]
    try:
        p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise EttleError("environment", f"could not run grite: {e}") from e
    try:
        env = json.loads(p.stdout or "{}")
    except json.JSONDecodeError as e:
        raise EttleError("source_error", f"grite returned non-JSON: {p.stderr[-400:]}") from e
    if not env.get("ok"):
        err = env.get("error") or {}
        raise EttleError(
            "source_error",
            f"grite {' '.join(args[:2])} failed: {err.get('message') or p.stderr[-400:]}",
            {"grite_error": err},
        )
    return env.get("data")


def encode(rec: dict) -> str:
    return f"```{FENCE}\n{json.dumps(rec, sort_keys=True, ensure_ascii=False)}\n```"


def decode(body: str) -> list[dict]:
    out = []
    for m in _BLOCK_RE.finditer(body or ""):
        try:
            r = json.loads(m.group(1))
            if isinstance(r, dict):
                out.append(r)
        except json.JSONDecodeError:
            continue
    return out


class GriteStore(Store):
    backend = "grite"

    def __init__(self, root: Path, slug: str):
        super().__init__()
        self.root = Path(root)
        self.slug = slug
        self._issue_for_key: dict[tuple[str, str], str] | None = None
        self._cache: dict[str, list[dict]] | None = None
        self._closed: set[str] = set()

    # reading ---------------------------------------------------------------
    def _load(self) -> dict[str, list[dict]]:
        if self._cache is not None:
            return self._cache
        run_grite(self.root, "export", "--format", "json")
        export_path = self.root / ".grite" / "export.json"
        try:
            data = json.loads(export_path.read_text())
        except (OSError, json.JSONDecodeError) as e:
            raise EttleError("source_error", f"cannot read grite export: {e}") from e
        mine: dict[str, tuple[str, str]] = {}  # issue_id -> (stream, key digest)
        self._closed: set[str] = set()
        for iss in data.get("issues", []):
            labels = set(iss.get("labels") or [])
            if f"ettle:project:{self.slug}" not in labels:
                continue
            stream = next((x.split(":", 2)[2] for x in labels if x.startswith("ettle:stream:")), None)
            key = next((x.split(":", 2)[2] for x in labels if x.startswith("ettle:key:")), None)
            if stream and key:
                mine[iss["issue_id"]] = (stream, key)
                if iss.get("state") == "closed":
                    self._closed.add(iss["issue_id"])
        streams: dict[str, list[dict]] = {"events": [], "proposals": [], "audit": []}
        self._issue_for_key = {}
        for iss_id, (stream, key) in mine.items():
            self._issue_for_key[(stream, key)] = iss_id
        for ev in data.get("events", []):
            owner = mine.get(ev.get("issue_id"))
            if not owner:
                continue
            kind = ev.get("kind") or {}
            body = None
            if "IssueCreated" in kind:
                body = kind["IssueCreated"].get("body")
            elif "CommentAdded" in kind:
                body = kind["CommentAdded"].get("body")
            if body:
                streams.setdefault(owner[0], []).extend(decode(body))
        self._cache = {k: sort_records(v) for k, v in streams.items()}
        return self._cache

    def read(self, stream: str) -> list[dict[str, Any]]:
        return list(self._load().get(stream, []))

    # writing ---------------------------------------------------------------
    def append(self, stream: str, records: Iterable[dict[str, Any]]) -> int:
        records = list(records)
        if not records:
            return 0
        self._load()
        assert self._issue_for_key is not None
        n = 0
        for rec in records:
            key = record_key(stream, rec)
            kd = digest(key, 12)
            iss = self._issue_for_key.get((stream, kd))
            if iss is None:
                data = run_grite(
                    self.root,
                    "issue", "create",
                    "--title", f"[ettle] {key}",
                    "--body", encode(rec),
                    "--label", f"ettle:project:{self.slug}",
                    "--label", f"ettle:stream:{stream}",
                    "--label", f"ettle:key:{kd}",
                )
                self._issue_for_key[(stream, kd)] = data["issue_id"]
            else:
                run_grite(self.root, "issue", "comment", iss, "--body", encode(rec))
            iss = self._issue_for_key[(stream, kd)]
            if stream == "events" and rec.get("op") == "retire" and iss not in self._closed:
                run_grite(self.root, "issue", "close", iss)
                self._closed.add(iss)
            elif stream == "events" and rec.get("op") == "upsert" and iss in self._closed:
                run_grite(self.root, "issue", "reopen", iss)
                self._closed.discard(iss)
            n += 1
        self._cache = None
        return n

    def describe(self) -> dict[str, Any]:
        return {"backend": self.backend, "root": str(self.root), "labels": f"ettle:project:{self.slug}"}
