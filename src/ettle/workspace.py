"""Workspace and project configuration.

A workspace is any directory (normally a git repository) with an ``ettle.yaml``.
Each project is a folder under ``projects/<slug>/`` with a ``project.yaml``:

    name: Kerbside delivery pilot
    phase: bench            # where the project started; gate decisions move it on
    gates: gates.yaml       # gate definitions, relative to the project folder
    sources:
      - {name: docs, type: docs, path: docs}
      - {name: bom, type: bom, path: bom.csv}
      - {name: tracker, type: github, repo: example/robot}
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ettle.errors import EttleError

WORKSPACE_FILE = "ettle.yaml"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class WorkspaceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    name: Optional[str] = Field(None, description="The programme's name, shown by `ettle status --all`.")
    description: Optional[str] = None
    store: Literal["jsonl", "grite"] = "jsonl"
    projects_dir: str = "projects"


class SourceConfig(BaseModel):
    """One configured source. Fields beyond name/type are the connector's options."""

    model_config = ConfigDict(extra="allow")

    name: str
    type: str

    @property
    def options(self) -> dict[str, Any]:
        return dict(self.model_extra or {})


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: Optional[str] = None
    description: Optional[str] = None
    role: Optional[str] = Field(
        None, description="What the project is in the programme, e.g. subsystem or integration."
    )
    depends_on: list[str] = Field(
        default_factory=list, description="Projects this one depends on (gates that span projects add their own)."
    )
    phase: str = "requirements"
    as_of: Optional[date] = Field(
        None, description="Freeze 'today' for this project (examples and fixtures)."
    )
    gates: str = "gates.yaml"
    sources: list[SourceConfig] = Field(default_factory=list)


def _load_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except FileNotFoundError as e:
        raise EttleError("not_found", f"missing file: {path}") from e
    except yaml.YAMLError as e:
        raise EttleError("validation_error", f"bad YAML in {path}: {e}") from e
    if not isinstance(data, dict):
        raise EttleError("validation_error", f"{path} must hold a mapping")
    return data


def find_root(start: Path | None = None) -> Path:
    env = os.environ.get("ETTLE_ROOT")
    if env and start is None:
        p = Path(env).resolve()
        if (p / WORKSPACE_FILE).exists():
            return p
        raise EttleError("environment", f"ETTLE_ROOT={env} has no {WORKSPACE_FILE}")
    p = (start or Path.cwd()).resolve()
    for cand in (p, *p.parents):
        if (cand / WORKSPACE_FILE).exists():
            return cand
    raise EttleError(
        "environment",
        f"no {WORKSPACE_FILE} found from {p} upwards",
        {"hint": "run `ettle init`, or pass --root"},
    )


class Workspace:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        try:
            self.config = WorkspaceConfig.model_validate(_load_yaml(self.root / WORKSPACE_FILE))
        except ValidationError as e:
            raise EttleError("validation_error", f"bad {WORKSPACE_FILE}: {e}") from e
        self._stores: dict[str, Any] = {}

    @classmethod
    def find(cls, root: str | Path | None = None) -> Workspace:
        if root is not None:
            r = Path(root).resolve()
            if not (r / WORKSPACE_FILE).exists():
                raise EttleError("environment", f"{r} has no {WORKSPACE_FILE}")
            return cls(r)
        return cls(find_root())

    @property
    def projects_dir(self) -> Path:
        return self.root / self.config.projects_dir

    def project_slugs(self) -> list[str]:
        if not self.projects_dir.is_dir():
            return []
        return sorted(
            p.name for p in self.projects_dir.iterdir() if (p / "project.yaml").exists()
        )

    def project_dir(self, slug: str) -> Path:
        if not SLUG_RE.match(slug):
            raise EttleError("invalid_args", f"bad project slug {slug!r}: use lowercase, digits, -")
        d = self.projects_dir / slug
        if not (d / "project.yaml").exists():
            raise EttleError(
                "not_found", f"no project {slug!r}", {"projects": self.project_slugs()}
            )
        return d

    def project(self, slug: str) -> ProjectConfig:
        d = self.project_dir(slug)
        try:
            return ProjectConfig.model_validate(_load_yaml(d / "project.yaml"))
        except ValidationError as e:
            raise EttleError("validation_error", f"bad project.yaml for {slug}: {e}") from e

    def store(self, slug: str):
        """The event store for a project (backend chosen in ettle.yaml)."""
        if slug not in self._stores:
            from ettle.store import open_store

            self._stores[slug] = open_store(self, slug)
        return self._stores[slug]

    def policy_path(self) -> Path:
        return self.root / "policy.yaml"
