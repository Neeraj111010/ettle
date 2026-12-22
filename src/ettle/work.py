"""Turn what a gate is missing into grite work items.

``ettle work sync <project> [gate]`` keeps one open grite issue per failing
required item of the gate(s), labelled::

    ettle:gap  ettle:project:<slug>  ettle:gate:<gate>  ettle:item:<item>

The body lists exactly what is missing. When the list changes, ettle comments
with the new list; when the item passes (or is waived), ettle comments and
closes the issue. Agents and people then find the work with grite as usual,
for example ``grite issue list --label ettle:gap --json``, and can claim it
with grite's locks. This works whichever store backend the workspace uses.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from ettle.fold import fold
from ettle.gates import check_gate, current_phase, load_gates, next_gates
from ettle.model import digest
from ettle.programme import Programme
from ettle.store.grite import run_grite
from ettle.workspace import Workspace

MARK = "ettle-gap-digest:"


def _body(slug: str, gate: str, item: dict[str, Any]) -> str:
    lines = [
        f"Gate `{gate}` of project `{slug}` is missing evidence for item `{item['id']}`.",
        "",
        f"**{item['say']}**",
        "",
        item.get("summary", ""),
        "",
    ]
    for m in item.get("missing", []):
        lines.append(f"- {m['what']}")
        for nm in m.get("near_misses", []):
            lines.append(f"  - {nm['ref']}: {'; '.join(nm['why_not'])}")
    for nm in item.get("near_misses", []):
        lines.append(f"- near miss {nm['ref']}: {'; '.join(nm['why_not'])}")
    if item.get("hint"):
        lines += ["", f"Hint: {item['hint']}"]
    lines += ["", f"Check again with `ettle gate check {slug} {gate}`.", "",
              f"<!-- {MARK}{digest(item.get('missing', []), 16)} -->"]
    return "\n".join(lines)


def _existing(root: Path, slug: str) -> dict[tuple[str, str], dict[str, Any]]:
    run_grite(root, "export", "--format", "json")
    data = json.loads((root / ".grite" / "export.json").read_text())
    bodies: dict[str, str] = {}
    for ev in data.get("events", []):
        k = ev.get("kind") or {}
        b = (k.get("IssueCreated") or k.get("CommentAdded") or {}).get("body")
        if b and MARK in b:
            bodies[ev["issue_id"]] = b
    out = {}
    for iss in data.get("issues", []):
        labels = set(iss.get("labels") or [])
        if "ettle:gap" not in labels or f"ettle:project:{slug}" not in labels:
            continue
        g = next((x.split(":", 2)[2] for x in labels if x.startswith("ettle:gate:")), None)
        it = next((x.split(":", 2)[2] for x in labels if x.startswith("ettle:item:")), None)
        if g and it:
            b = bodies.get(iss["issue_id"], "")
            last = b.split(MARK, 1)[1].split(" ", 1)[0] if MARK in b else None
            out[(g, it)] = {"issue_id": iss["issue_id"], "state": iss.get("state"), "digest": last}
    return out


def work_sync(ws: Workspace, slug: str, gate_id: str | None, as_of: date, dry_run: bool = False) -> dict[str, Any]:
    cfg = ws.project(slug)
    gates = load_gates(ws.project_dir(slug) / cfg.gates)
    st = fold(ws.store(slug).events())
    phase = current_phase(gates, cfg.phase, st)
    targets = [gates.get(gate_id)] if gate_id else next_gates(gates, phase)
    have = {} if dry_run else _existing(ws.root, slug)
    actions = []
    for g in targets:
        res = check_gate(st, gates, g.id, as_of, phase, programme=Programme(ws), project=slug)
        for item in res["items"]:
            key = (g.id, item["id"])
            cur = have.get(key)
            failing = not item["passed"] and "waived" not in item and item["level"] == "required"
            if failing:
                body = _body(slug, g.id, item)
                d = digest(item.get("missing", []), 16)
                if cur is None:
                    actions.append({"action": "create", "gate": g.id, "item": item["id"]})
                    if not dry_run:
                        r = run_grite(ws.root, "issue", "create", "--title", f"[{g.id}] {item['say']}",
                                      "--body", body, "--label", "ettle:gap", "--label", f"ettle:project:{slug}",
                                      "--label", f"ettle:gate:{g.id}", "--label", f"ettle:item:{item['id']}")
                        actions[-1]["issue_id"] = r["issue_id"]
                elif cur["state"] == "closed" or cur["digest"] != d:
                    actions.append({"action": "update", "gate": g.id, "item": item["id"], "issue_id": cur["issue_id"]})
                    if not dry_run:
                        if cur["state"] == "closed":
                            run_grite(ws.root, "issue", "reopen", cur["issue_id"])
                        run_grite(ws.root, "issue", "comment", cur["issue_id"], "--body", body)
            elif cur is not None and cur["state"] != "closed":
                why = "waived" if "waived" in item else "now passes"
                actions.append({"action": "close", "gate": g.id, "item": item["id"], "issue_id": cur["issue_id"]})
                if not dry_run:
                    run_grite(ws.root, "issue", "comment", cur["issue_id"], "--body",
                              f"Item `{item['id']}` of gate `{g.id}` {why} as of {as_of.isoformat()}. Closing.")
                    run_grite(ws.root, "issue", "close", cur["issue_id"])
    return {"project": slug, "gates": [g.id for g in targets], "dry_run": dry_run, "actions": actions}
