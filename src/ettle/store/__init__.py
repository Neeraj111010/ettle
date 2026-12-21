"""Event stores.

A store keeps three append-only streams per project:

* ``events``: the lifecycle log (the truth)
* ``proposals``: what agents proposed and how humans resolved it
* ``audit``: a hash-chained record of every agent write attempt and every approval

Two backends implement the same interface:

* ``jsonl`` (default): one JSON Lines file per stream inside the project folder.
  Reviewable in pull requests, merged by git's union driver.
* ``grite``: records live in grite's write-ahead log under ``refs/grite/*``, one
  grite issue per lifecycle object, one comment per record. You get grite's
  crash-safe appends, CRDT merge on sync and per-actor identity, and the
  working tree stays clean.

Ordering never depends on the backend or on file order: readers sort records by
``(ts, id)``, so every clone folds the same log to the same state.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ettle.store.base import Store
    from ettle.workspace import Workspace


def open_store(ws: "Workspace", slug: str) -> "Store":
    kind = ws.config.store
    if kind == "grite":
        from ettle.store.grite import GriteStore

        return GriteStore(ws.root, slug)
    from ettle.store.jsonl import JsonlStore

    return JsonlStore(ws.projects_dir / slug)
