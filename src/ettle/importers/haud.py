"""haud run reports to ettle records.

A haud run report (format ``haud/report-0.1``, ``docs/evidence.md`` in the
haud repository) says what the safety shield did over one run: the rules it
checked and the text each came from, the seeds, and per-episode counts and
totals of interventions, blocked actions, traps and violations. It becomes one
``evidence`` record of type ``shield_report`` with those totals, the rules,
and, from the report file, its sha256.

What the report cannot say is which hazards its rules mitigate: that is the
team's hazard log. Give ``hazards``, a mapping from a rule (its id such as
``R1``, its ASP text or its source sentence, or ``"*"`` for every rule) to a
hazard id or a list of them, and the evidence ``supports`` those hazards and
records which rules stand for each (``hazard_rules``). Rules that map to no
hazard are listed in ``unmapped_rules``, never guessed. Other options: ``id``
(the evidence id), ``supports`` (more ``kind:id`` references, for example a
requirement), ``title``.

A report has two violation counts, kept apart as haud keeps them:
``env_violations`` (steps the environment itself flagged; the one to cite) and
``violations`` (steps after which the shield's own rules were broken in its
model). A gate item can require both to be zero, for example::

    each:
      kind: hazard
      where: {severity: [high, critical], status: {ne: closed}}
      has: {kind: evidence, via: supports, where: {type: shield_report, env_violations: 0}}
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Any

from ettle.errors import EttleError

FORMAT = "0.1"
_COUNTS = ("episodes", "steps", "interventions", "blocked", "traps", "violations", "env_violations", "unknown_states")


def _ref(h: Any) -> str:
    h = str(h)
    return h if ":" in h else f"hazard:{h}"


def _hazard_map(hazards: Any, rules: list[dict[str, Any]]) -> tuple[dict[str, list[str]], list[str]]:
    """{hazard ref: [rule ids]} and the rule ids that map to no hazard."""
    if hazards in (None, {}):
        return {}, [r["id"] for r in rules]
    if not isinstance(hazards, dict):
        raise EttleError("invalid_args", "hazards is a mapping of rule (id, ASP or source text, or \"*\") to hazard ids")
    out: dict[str, list[str]] = {}
    mapped: set[str] = set()
    known = {k for r in rules for k in (r["id"], r.get("asp"), r.get("source")) if k} | {"*"}
    unknown = [k for k in hazards if k not in known]
    if unknown:
        raise EttleError("invalid_args", f"hazards names rules the report does not have: {', '.join(map(str, unknown))}",
                         {"rules": [r["id"] for r in rules]})
    for r in rules:
        for key in ("*", r["id"], r.get("asp"), r.get("source")):
            if key and key in hazards:
                hs = hazards[key] if isinstance(hazards[key], list) else [hazards[key]]
                for h in hs:
                    ids = out.setdefault(_ref(h), [])
                    if r["id"] not in ids:
                        ids.append(r["id"])
                mapped.add(r["id"])
    return out, [r["id"] for r in rules if r["id"] not in mapped]


def convert(payload: Any, options: dict, uri: str | None = None, raw: bytes | None = None) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or payload.get("haud_report") != FORMAT:
        raise EttleError("invalid_args", f'not a haud/report-{FORMAT} run report (haud_report must be "{FORMAT}")')
    missing = [k for k in ("run", "rules", "totals") if k not in payload]
    if missing:
        raise EttleError("invalid_args", f"haud report is missing {', '.join(missing)}")
    totals = payload["totals"] if isinstance(payload["totals"], dict) else {}
    bad = [k for k in _COUNTS if not isinstance(totals.get(k), int)]
    if bad:
        raise EttleError("invalid_args", f"haud report totals lack integer {', '.join(bad)}")
    rules = [r for r in payload["rules"] if isinstance(r, dict) and r.get("id")]
    if len(rules) != len(payload["rules"]):
        raise EttleError("invalid_args", "every rule in a haud report needs an id")

    hazard_rules, unmapped = _hazard_map(options.get("hazards"), rules)
    extra = options.get("supports") or []
    supports = list(hazard_rules) + [s for s in (extra if isinstance(extra, list) else [extra]) if s not in hazard_rules]

    recorded_on = payload.get("created")
    if recorded_on:
        try:
            date.fromisoformat(str(recorded_on))
        except ValueError:
            recorded_on = None
    seeds = [s for s in payload.get("seeds") or [] if isinstance(s, int)]
    run = str(payload["run"])
    eid = str(options.get("id") or re.sub(r"[^A-Za-z0-9._-]+", "-", f"haud-{run}"))
    env = payload.get("env_id")
    shield = payload.get("shield") if isinstance(payload.get("shield"), dict) else {}
    ev: dict[str, Any] = {
        "type": "shield_report",
        "title": options.get("title") or f"haud shield report: {run}" + (f" on {env}" if env else ""),
        "uri": uri,
        "supports": supports,
        "recorded_on": recorded_on,
        "run": run,
        "environment": env,
        "policy": payload.get("policy"),
        "haud_version": payload.get("haud_version"),
        "on_unsafe": shield.get("on_unsafe"),
        **{k: totals[k] for k in _COUNTS},
        "rules_checked": len(rules),
        "rules": [{k: r[k] for k in ("id", "asp", "source") if r.get(k)} for r in rules],
        "hazard_rules": hazard_rules,
        "unmapped_rules": unmapped if options.get("hazards") else [],
        "seeds": {"first": min(seeds), "last": max(seeds), "count": len(seeds)} if seeds else None,
        "command": payload.get("command"),
    }
    if not rules:
        ev["notes"] = "The shield checked no rules: this run is a control, not evidence of a mitigation."
    if raw is not None:
        ev["sha256"] = hashlib.sha256(raw).hexdigest()
    clean = {k: v for k, v in ev.items() if v not in (None, [], {})}
    return [{"kind": "evidence", "id": eid, "fields": clean}]
