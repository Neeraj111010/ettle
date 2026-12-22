"""Field conditions, with explanations.

A condition is a mapping from a field path to a spec::

    {status: approved}                          # equals (for a list field: contains)
    {severity: [high, critical]}                # one of
    {severity: {in: [high, critical]}, status: {ne: closed}}
    {valid_until: {gte: $as_of}}                # dates; also $as_of-90d, $as_of+14d
    {evidence: {nonempty: true}}
    {firmware.main: {exists: true}}

``failures(obj, where, ctx)`` returns one plain sentence per failed condition,
so a gate can say exactly why an object did not count.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from ettle.errors import EttleError

OPS = {"eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "contains", "nonempty", "exists"}
_ASOF_RE = re.compile(r"^\$as_of(?:([+-])(\d+)d)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def resolve(value: Any, ctx: dict[str, Any]) -> Any:
    if isinstance(value, str):
        m = _ASOF_RE.match(value.strip())
        if m:
            d: date = ctx["as_of"]
            if m.group(1):
                n = int(m.group(2))
                d = d + timedelta(days=n if m.group(1) == "+" else -n)
            return d
    if isinstance(value, list):
        return [resolve(v, ctx) for v in value]
    return value


def _as_date(v: Any) -> date | None:
    if isinstance(v, date):
        return v
    if isinstance(v, str) and _DATE_RE.match(v):
        try:
            return date.fromisoformat(v)
        except ValueError:
            return None
    return None


def _cmp_pair(a: Any, b: Any) -> tuple[Any, Any] | None:
    da, db = _as_date(a), _as_date(b)
    if da is not None and db is not None:
        return da, db
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return a, b
    if isinstance(a, str) and isinstance(b, str):
        return a, b
    return None


def _show(v: Any) -> str:
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, list):
        return "[" + ", ".join(_show(x) for x in v) + "]"
    if v is None:
        return "missing"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _norm(v: Any) -> Any:
    d = _as_date(v)
    return d if d is not None else v


def _eq(a: Any, b: Any) -> bool:
    return _norm(a) == _norm(b)


def check_op(field: str, actual: Any, op: str, expected: Any) -> str | None:
    """None if the condition holds, else a sentence saying why not."""
    if op not in OPS:
        raise EttleError("validation_error", f"unknown operator {op!r} on {field}", {"ops": sorted(OPS)})
    if op == "exists":
        present = actual is not None
        return None if present == bool(expected) else (
            f"{field} is missing" if expected else f"{field} is set ({_show(actual)})"
        )
    if op == "nonempty":
        has = actual not in (None, "", [], {})
        return None if has == bool(expected) else (f"{field} is empty" if expected else f"{field} is not empty")
    if actual is None:
        return f"{field} is missing (needs {op} {_show(expected)})"
    if op == "eq":
        if isinstance(actual, list):
            return None if any(_eq(x, expected) for x in actual) else f"{field} {_show(actual)} does not include {_show(expected)}"
        return None if _eq(actual, expected) else f"{field} is {_show(actual)}, needs {_show(expected)}"
    if op == "ne":
        return None if not _eq(actual, expected) else f"{field} is {_show(actual)}"
    if op in ("in", "not_in"):
        opts = expected if isinstance(expected, list) else [expected]
        vals = actual if isinstance(actual, list) else [actual]
        hit = any(_eq(v, o) for v in vals for o in opts)
        if op == "in":
            return None if hit else f"{field} is {_show(actual)}, needs one of {_show(opts)}"
        return None if not hit else f"{field} is {_show(actual)}, must not be one of {_show(opts)}"
    if op == "contains":
        vals = actual if isinstance(actual, list) else [actual]
        return None if any(_eq(v, expected) for v in vals) else f"{field} {_show(actual)} does not include {_show(expected)}"
    pair = _cmp_pair(actual, expected)
    if pair is None:
        return f"{field} is {_show(actual)}, cannot compare with {_show(expected)}"
    a, b = pair
    ok = {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
    if isinstance(a, date):
        words = {"gt": "after", "gte": "on or after", "lt": "before", "lte": "on or before"}[op]
    else:
        words = {"gt": "above", "gte": "at least", "lt": "below", "lte": "at most"}[op]
    return None if ok else f"{field} is {_show(actual)}, needs {words} {_show(b)}"


def failures(obj: Any, where: dict[str, Any] | None, ctx: dict[str, Any]) -> list[str]:
    """Conditions in ``where`` that ``obj`` (an ettle.fold.Obj) does not meet."""
    out: list[str] = []
    for fld, spec in (where or {}).items():
        actual = obj.get(fld)
        if isinstance(spec, dict):
            for op, expected in spec.items():
                msg = check_op(fld, actual, op, resolve(expected, ctx))
                if msg:
                    out.append(msg)
        elif isinstance(spec, list):
            msg = check_op(fld, actual, "in", resolve(spec, ctx))
            if msg:
                out.append(msg)
        else:
            msg = check_op(fld, actual, "eq", resolve(spec, ctx))
            if msg:
                out.append(msg)
    return out


_OP_WORDS = {"eq": "=", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=",
             "in": "in", "not_in": "not in", "contains": "includes"}


def describe(where: dict[str, Any] | None, ctx: dict[str, Any] | None = None) -> str:
    """A short, readable form of a condition, with $as_of resolved when ctx is given."""
    if not where:
        return "any"
    parts = []
    for fld, spec in where.items():
        specs = spec.items() if isinstance(spec, dict) else [("in" if isinstance(spec, list) else "eq", spec)]
        for op, v in specs:
            v = resolve(v, ctx) if ctx else v
            if op == "nonempty":
                parts.append(f"{fld} present" if v else f"{fld} empty")
            elif op == "exists":
                parts.append(f"{fld} set" if v else f"{fld} unset")
            elif op == "eq":
                parts.append(f"{fld}={_show(v)}")
            else:
                parts.append(f"{fld} {_OP_WORDS.get(op, op)} {_show(v)}")
    return ", ".join(parts)


def first_condition(where: dict[str, Any] | None) -> dict[str, Any]:
    """The first condition of a where clause (by convention the type or stage)."""
    if not where:
        return {}
    k = next(iter(where))
    return {k: where[k]}
