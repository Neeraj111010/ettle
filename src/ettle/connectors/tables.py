"""CSV and BOM connectors.

``csv``: one object per row of a CSV file::

    - {name: robots, type: csv, kind: robot, path: robots.csv}
    - {name: cal, type: csv, kind: calibration, path: cal.csv,
       columns: {"Unit": robot, "Cal type": type}, id_column: id}

Headers are normalised (``Lead time (days)`` becomes ``lead_time_days``),
dotted headers nest (``firmware.main``), list fields split on ``;`` or ``,``.

``bom``: a CSV connector preset for a bill of materials. It knows the usual
header spellings (Part No, MPN, Qty, Vendor, Lead time (weeks), Need by, ...).
"""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path
from typing import Any

from ettle.connectors.base import Connector, FetchResult, Record, nest, norm_header, split_cell
from ettle.errors import EttleError
from ettle.model import coerce_fields, list_fields

BOM_ALIASES = {
    "part_number": "id", "part_no": "id", "part": "id", "pn": "id", "mpn": "id",
    "sku": "id", "item": "id",
    "quantity": "qty", "qty_per_robot": "qty",
    "vendor": "supplier", "manufacturer": "supplier",
    "lead_time": "lead_time_days", "lead_time_days": "lead_time_days",
    "lead_days": "lead_time_days",
    "need_by": "needed_by", "required_by": "needed_by", "needed": "needed_by",
    "order_status": "status", "state": "status",
    "ordered": "ordered_on", "order_date": "ordered_on",
    "expected": "eta", "expected_delivery": "eta", "delivery_date": "eta",
    "desc": "description", "name": "description",
    "critical_path": "critical", "long_lead": "critical",
    "cost": "unit_cost", "unit_price": "unit_cost",
}
BOM_WEEKS = {"lead_time_weeks", "lead_weeks"}
BOM_STATUS = {
    "": None, "todo": "not_ordered", "not ordered": "not_ordered", "to order": "not_ordered",
    "quoted": "quoted", "rfq": "quoted", "ordered": "ordered", "po placed": "ordered",
    "shipped": "shipped", "in transit": "shipped", "received": "received",
    "delivered": "received", "in stock": "received", "cancelled": "cancelled",
}


class CsvConnector(Connector):
    type = "csv"

    def kind(self) -> str:
        k = self.options.get("kind")
        if not k:
            raise EttleError("validation_error", f"source {self.name!r} needs kind")
        return k

    def fetch(self, watermark: Any = None) -> FetchResult:
        p = self.path()
        try:
            text = p.read_text(encoding="utf-8-sig")
        except FileNotFoundError as e:
            raise EttleError("source_error", f"{self.name}: no file {p}") from e
        return FetchResult(raw={"path": str(p.relative_to(self.project_dir)) if p.is_relative_to(self.project_dir) else str(p), "text": text}, complete=True)

    def aliases(self) -> dict[str, str]:
        return {norm_header(k): v for k, v in (self.options.get("columns") or {}).items()}

    def map_row(self, row: dict[str, str]) -> dict[str, Any]:
        al = self.aliases()
        out: dict[str, Any] = {}
        for h, v in row.items():
            if h is None:
                continue
            key = al.get(norm_header(h), norm_header(h))
            v = (v or "").strip()
            if v in ("", "-", "—", "n/a", "N/A"):
                continue
            out[key] = v
        return out

    def normalize(self, raw: Any) -> list[Record]:
        return self.normalize_with_warnings(raw)[0]

    def normalize_with_warnings(self, raw: Any) -> tuple[list[Record], list[str]]:
        warnings = []
        kind = self.kind()
        lists = list_fields(kind)
        id_col = norm_header(self.options.get("id_column", "id"))
        recs = []
        reader = csv.DictReader(raw["text"].splitlines())
        for n, row in enumerate(reader, 2):
            data = self.map_row(row)
            oid = data.pop(id_col, None) or data.pop("id", None)
            if not oid:
                warnings.append(f'{raw["path"]}:{reader.line_num}: no value in id column "{id_col}"')
                continue
            data = {k: split_cell(lists, k, v) if isinstance(v, str) else v for k, v in data.items()}
            data = coerce_fields(kind, nest(self.post(data)))
            recs.append(Record(kind=kind, object_id=str(oid), data=data, locator=f"{raw['path']}:{n}"))
        return recs, warnings

    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        return data


class BomConnector(CsvConnector):
    type = "bom"

    def kind(self) -> str:
        return "part"

    def aliases(self) -> dict[str, str]:
        return {**BOM_ALIASES, **super().aliases()}

    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        for wk in BOM_WEEKS:
            if wk in data:
                try:
                    data["lead_time_days"] = round(float(data.pop(wk)) * 7)
                except ValueError:
                    pass
        st = data.get("status")
        if isinstance(st, str):
            data["status"] = BOM_STATUS.get(st.strip().lower(), st.strip().lower().replace(" ", "_"))
            if data["status"] is None:
                data.pop("status")
        return data


def file_sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()
