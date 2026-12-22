"""graith evaluation receipts to ettle records.

A graith receipt (format ``graith/0.1``, ``receipt-0.1.schema.json`` in the
graith repository) holds one evaluation of one robot skill: per-episode results,
summary metrics with confidence intervals, the seeds, and how it was produced.
It becomes:

* a ``test_run``: the evaluation, its metrics (means, and ``metrics_ci95``), the
  environment, seeds and run date. graith 0.1 evaluates skills in Gymnasium
  environments, so the stage is ``sim`` unless the ``stage`` option says
  otherwise.
* an ``evidence`` record of type ``eval_receipt`` pointing at the receipt, with
  its sha256 when read from a file, supporting the test run.

A receipt does not say whether the skill is good enough: that is the team's
call. Give ``pass_if`` (conditions on metric means, in ettle's condition
language, e.g. ``{violation_pct: {lte: 0}, success_pct: {gte: 95}}``) and the
result is ``pass`` or ``fail`` with each criterion recorded. Without it the
result is ``inconclusive``. Other options: ``id``, ``requirements`` (a list, or
a mapping of evaluation id to a list), ``robot``, ``model``, ``stage``;
``pass_if`` may also be a mapping of evaluation id to conditions.

A whole bundle (a folder with ``graith.toml``) also gives a ``model`` record for
the skill (name, version, policy kind, the hashes of its files), and each
evaluation's receipt a test run linked to it. Reading ``graith.toml`` needs
Python 3.11 or newer (``tomllib``), or the ``tomli`` package.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from ettle.errors import EttleError
from ettle.where import OPS, check_op


def _id(r: dict, options: dict) -> str:
    if options.get("id"):
        return str(options["id"])
    raw = f"{r.get('skill')}-{r.get('evaluation')}-{r.get('skill_version')}"
    return re.sub(r"[^A-Za-z0-9._-]+", "-", raw)


def _conditions_for(pass_if: Any, evaluation: str) -> Any:
    """``pass_if`` is either conditions ({metric: {op: value}}) or, per evaluation,
    {evaluation-id: conditions}. A mapping of other evaluations gives none for this one."""
    if not isinstance(pass_if, dict) or not pass_if:
        return pass_if
    if evaluation in pass_if:
        return pass_if[evaluation]
    is_condition = all(not isinstance(v, dict) or set(v) <= OPS for v in pass_if.values())
    return pass_if if is_condition else None


def _criteria(pass_if: Any, means: dict[str, float]) -> tuple[str | None, list[dict[str, Any]]]:
    if not pass_if:
        return None, []
    if not isinstance(pass_if, dict):
        raise EttleError("invalid_args", "pass_if is a mapping of metric to condition, e.g. {violation_pct: {lte: 0}}")
    out = []
    for metric, spec in pass_if.items():
        specs = spec.items() if isinstance(spec, dict) else [("eq", spec)]
        for op, want in specs:
            actual = means.get(metric)
            why = check_op(metric, actual, op, want)
            out.append({"metric": metric, "op": op, "value": want, "actual": actual, "ok": why is None,
                        **({"why_not": why} if why else {})})
    return ("pass" if all(c["ok"] for c in out) else "fail"), out


def convert(payload: Any, options: dict, uri: str | None = None, raw: bytes | None = None) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or payload.get("graith_receipt") != "0.1":
        raise EttleError("invalid_args", "not a graith/0.1 receipt (graith_receipt must be \"0.1\")")
    missing = [k for k in ("skill", "skill_version", "evaluation", "metrics") if k not in payload]
    if missing:
        raise EttleError("invalid_args", f"graith receipt is missing {', '.join(missing)}")
    tid = _id(payload, options)
    metrics = {k: v for k, v in (payload.get("metrics") or {}).items() if isinstance(v, dict)}
    means = {k: v.get("mean") for k, v in metrics.items() if isinstance(v.get("mean"), (int, float))}
    evaluation = str(payload["evaluation"])
    result, criteria = _criteria(_conditions_for(options.get("pass_if"), evaluation), means)
    run_on = payload.get("date")
    if run_on:
        try:
            date.fromisoformat(str(run_on))
        except ValueError:
            run_on = None
    seeds = payload.get("seeds") or {}
    tr: dict[str, Any] = {
        "title": f"graith {payload['skill']} {payload['skill_version']}: {payload['evaluation']}",
        "stage": options.get("stage", "sim"),
        "environment": payload.get("env_id"),
        "run_on": run_on,
        "skill": payload["skill"],
        "skill_version": payload["skill_version"],
        "evaluation": payload["evaluation"],
        "seeds": {k: seeds[k] for k in ("first", "last", "split") if k in seeds},
        "episodes": len(payload.get("episodes") or []) or None,
        "shielded": payload.get("shielded"),
        "origin": payload.get("origin"),
        "metrics": means,
        "metrics_ci95": {k: v.get("ci95") for k, v in metrics.items() if isinstance(v.get("ci95"), (int, float))},
        "command": payload.get("command"),
    }
    if result:
        tr["result"] = result
        tr["criteria"] = criteria
    else:
        tr["result"] = "inconclusive"
        tr["notes"] = "No pass criterion was given (pass_if), so the result is inconclusive."
    reqs = options.get("requirements")
    if isinstance(reqs, dict):
        reqs = reqs.get(evaluation)
    if reqs:
        tr["requirements"] = reqs if isinstance(reqs, list) else [reqs]
    for k in ("robot", "model"):
        if options.get(k):
            tr[k] = options[k]
    ev_id = f"{tid}-receipt"
    ev: dict[str, Any] = {
        "type": "eval_receipt",
        "title": f"graith receipt: {payload['skill']} {payload['skill_version']} on {payload['evaluation']}",
        "uri": uri,
        "supports": [f"test_run:{tid}"],
        "recorded_on": run_on,
        "payload_sha256": payload.get("payload_sha256") or None,
    }
    if raw is not None:
        ev["sha256"] = hashlib.sha256(raw).hexdigest()
    if payload.get("imported_from"):
        ev["imported_from"] = payload["imported_from"]
    tr["evidence"] = [uri] if uri else [f"evidence:{ev_id}"]
    clean = lambda d: {k: v for k, v in d.items() if v not in (None, [], {})}  # noqa: E731
    return [
        {"kind": "test_run", "id": tid, "fields": clean(tr)},
        {"kind": "evidence", "id": ev_id, "fields": clean(ev)},
    ]


def _toml(text: str) -> dict[str, Any]:
    try:
        import tomllib  # Python 3.11+
    except ModuleNotFoundError:  # pragma: no cover - depends on the Python version
        try:
            import tomli as tomllib  # type: ignore[no-redef]
        except ModuleNotFoundError as e:
            raise EttleError("environment", "reading a graith bundle needs Python 3.11+ or the tomli package") from e
    return tomllib.loads(text)


def bundle(folder: Path, options: dict, uri: str | None = None) -> list[dict[str, Any]]:
    """A graith bundle folder: a ``model`` record for the skill and, for each evaluation
    whose receipt is present, a test run linked to it (plus the receipt as evidence)."""
    manifest = _toml((folder / "graith.toml").read_text(encoding="utf-8"))
    name, version = manifest.get("name"), manifest.get("version")
    if not name or not version:
        raise EttleError("invalid_args", f"{folder}/graith.toml has no name or version")
    mid = options.get("model") or re.sub(r"[^A-Za-z0-9._-]+", "-", f"{name}-{version}")
    pol = manifest.get("policy") or {}
    model: dict[str, Any] = {
        "title": f"graith skill {name} {version}",
        "version": str(version),
        "uri": uri or str(folder),
        "summary": manifest.get("summary"),
        "policy_kind": pol.get("kind"),
        "files_sha256": manifest.get("files") or None,
        "source_repo": (manifest.get("source") or {}).get("repo"),
        "source_commit": (manifest.get("source") or {}).get("commit"),
    }
    out = [{"kind": "model", "id": mid, "fields": {k: v for k, v in model.items() if v not in (None, [], {})}}]
    for ev in manifest.get("evaluation") or []:
        path = folder / str(ev.get("results", ""))
        if not ev.get("results") or not path.is_file():
            continue
        raw = path.read_bytes()
        rel = f"{uri.rstrip('/')}/{ev['results']}" if uri else str(path)
        recs = convert(json.loads(raw), {**options, "model": mid}, rel, raw)
        if ev.get("headline"):
            recs[0]["fields"]["headline"] = ev["headline"]
        out += recs
    return out
