"""Source connectors. All are read-only."""

from __future__ import annotations

from pathlib import Path

from ettle.connectors.base import Connector, FetchResult, Record
from ettle.connectors.docs import DocsConnector
from ettle.connectors.github import GitHubConnector
from ettle.connectors.tables import BomConnector, CsvConnector
from ettle.connectors.tools import GraithConnector, HaudConnector, WorldirConnector
from ettle.errors import EttleError
from ettle.workspace import SourceConfig

REGISTRY: dict[str, type[Connector]] = {
    "docs": DocsConnector,
    "csv": CsvConnector,
    "bom": BomConnector,
    "github": GitHubConnector,
    "worldir": WorldirConnector,
    "graith": GraithConnector,
    "haud": HaudConnector,
}


def make(src: SourceConfig, project_dir: Path) -> Connector:
    cls = REGISTRY.get(src.type)
    if cls is None:
        raise EttleError("validation_error", f"unknown source type {src.type!r}", {"types": sorted(REGISTRY)})
    return cls(src.name, src.options, project_dir)


__all__ = ["Connector", "FetchResult", "Record", "REGISTRY", "make"]
