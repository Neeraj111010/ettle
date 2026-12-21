"""JSON Lines backend: one file per stream in the project folder.

Crash safety: each record is one line, written with a single ``write`` under an
exclusive lock and flushed to disk. A torn last line (power loss mid-write) is
skipped on read and reported by ``ettle doctor``; earlier records are untouched.

Merges: ``ettle init`` marks ``*.jsonl`` in projects with git's ``union`` merge
driver, so two branches that both appended records merge without conflict.
Readers sort by ``(ts, id)``, so the merged order is deterministic.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ettle.store.base import STREAMS, Store, sort_records

try:  # POSIX advisory lock; Windows falls back to no lock
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]


@contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        if fcntl is not None:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield f
        finally:
            if fcntl is not None:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class JsonlStore(Store):
    backend = "jsonl"

    def __init__(self, project_dir: Path):
        super().__init__()
        self.dir = Path(project_dir)

    def path(self, stream: str) -> Path:
        if stream not in STREAMS:
            raise ValueError(stream)
        return self.dir / f"{stream}.jsonl"

    def read(self, stream: str) -> list[dict[str, Any]]:
        p = self.path(stream)
        if not p.exists():
            return []
        out = []
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith(("<<<<<<<", "=======", ">>>>>>>")):
                if line:
                    self.problems.append(f"{p.name}:{n}: merge conflict marker")
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                self.problems.append(f"{p.name}:{n}: malformed line skipped")
                continue
            if isinstance(rec, dict):
                out.append(rec)
        return sort_records(out)

    def append(self, stream: str, records: Iterable[dict[str, Any]]) -> int:
        lines = [
            json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            for r in records
        ]
        if not lines:
            return 0
        with _locked(self.path(stream)) as f:
            f.write("\n".join(lines) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return len(lines)

    def describe(self) -> dict[str, Any]:
        return {"backend": self.backend, "dir": str(self.dir)}
