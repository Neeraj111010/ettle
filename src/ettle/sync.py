"""Run a project's connectors and append what changed.

For each record a source returns, ettle compares it with what that same source
contributed last time:

* unchanged: nothing is written, so a re-sync is a no-op;
* changed: one ``upsert`` with the new values, and ``null`` for fields the source
  no longer sets;
* gone (only for sources that return everything): one ``retire``, but only for
  objects this source created.

Other writers (people, approved proposals, other sources) keep their fields:
an upsert from one source never clears a field another source set.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ettle import connectors
from ettle.errors import EttleError
from ettle.fold import fold
from ettle.model import Event, canonical, utcnow
from ettle.workspace import Workspace


def _watermarks_path(ws: Workspace, slug: str):
    return ws.project_dir(slug) / "watermarks.json"


def load_watermarks(ws: Workspace, slug: str) -> dict[str, Any]:
    p = _watermarks_path(ws, slug)
    return json.loads(p.read_text()) if p.exists() else {}


def sync(ws: Workspace, slug: str, only: str | None = None, now: datetime | None = None, dry_run: bool = False) -> dict[str, Any]:
    cfg = ws.project(slug)
    pdir = ws.project_dir(slug)
    store = ws.store(slug)
    now = now or utcnow()
    state = fold(store.events())
    marks = load_watermarks(ws, slug)
    report: dict[str, Any] = {"project": slug, "sources": [], "dry_run": dry_run}
    sources = [s for s in cfg.sources if only is None or s.name == only]
    if only and not sources:
        raise EttleError("not_found", f"no source {only!r} in {slug}", {"sources": [s.name for s in cfg.sources]})
    all_new: list[Event] = []
    for src in sources:
        conn = connectors.make(src, pdir)
        res = conn.run(marks.get(src.name))
        new: list[Event] = []
        seen: set[str] = set()
        for r in res.records:
            ref = f"{r.kind}:{r.object_id}"
            if ref in seen:
                continue  # first record wins within one fetch
            seen.add(ref)
            before = state.contributed.get((src.name, ref))
            obj = state.get(ref)
            data = {k: v for k, v in r.data.items() if v is not None}
            if before is not None and obj is not None and not obj.retired:
                delta = {k: v for k, v in data.items() if canonical(before.get(k)) != canonical(v)}
                for k in before:
                    if k not in data:
                        delta[k] = None
                if not delta:
                    continue
                data = delta
            new.append(
                Event(
                    ts=r.ts or now, project=slug, op="upsert", kind=r.kind, object_id=r.object_id,
                    data=data, source=conn.type, source_key=src.name, locator=r.locator,
                ).with_id()
            )
        retired = 0
        if res.complete:
            for (sk, ref), _ in list(state.contributed.items()):
                o = state.get(ref)
                if sk != src.name or ref in seen or o is None or o.retired or o.creator != src.name:
                    continue
                new.append(
                    Event(
                        ts=now, project=slug, op="retire", kind=o.kind, object_id=o.id,
                        source=conn.type, source_key=src.name, locator="missing from source",
                    ).with_id()
                )
                retired += 1
        report["sources"].append(
            {
                "name": src.name, "type": src.type, "records": len(res.records),
                "warnings": res.warnings,
                "upserts": len(new) - retired, "retired": retired, "complete": res.complete,
            }
        )
        all_new.extend(new)
        if res.watermark is not None:
            marks[src.name] = res.watermark
    if not dry_run:
        written = store.append_events(all_new)
        report["written"] = len(written)
        if marks:
            _watermarks_path(ws, slug).write_text(json.dumps(marks, indent=2, sort_keys=True) + "\n")
    else:
        report["written"] = 0
        report["would_write"] = len(all_new)
    return report
