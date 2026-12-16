"""VectorJoint project files (``.vectorjoint``).

A project links to a STEP file and keeps everything VectorJoint needs to redo the
cut files: all settings and overrides, plus where the cut files go. The STEP
file is linked, not copied, so re-exporting it from the CAD program still updates the
project (and Watch File keeps working). Several projects can use the same STEP
file, e.g. one for 3 mm plywood and one for 6 mm acrylic.

Paths are stored relative to the project file, so a folder holding the project
and the STEP file can be moved or shared as a whole. The absolute path is kept
as a fallback for when only the project file is moved.

Format (JSON)::

    {
      "format": "vectorjoint-project",
      "version": 1,
      "step": "box.step",
      "step_absolute": "/Users/me/Designs/box.step",
      "output": "box_cut",
      "settings": { ... Settings.to_dict() ... }
    }
"""
from __future__ import annotations

import json
import re
import os
from dataclasses import dataclass, field

from .settings import Settings

EXTENSION = ".vectorjoint"
FORMAT = "vectorjoint-project"
VERSION = 1


def is_project_path(path: str) -> bool:
    return path.lower().endswith(EXTENSION)


@dataclass
class Project:
    step: str                                 # absolute path of the linked STEP file
    settings: Settings = field(default_factory=Settings)
    output: str = ""                          # absolute output base path, "" = next to the STEP file

    def out_base(self) -> str:
        return self.output or os.path.splitext(self.step)[0] + "_cut"

    # ------------------------------------------------------------------
    def to_dict(self, project_path: str) -> dict:
        here = os.path.dirname(os.path.abspath(project_path))
        d = {
            "format": FORMAT,
            "version": VERSION,
            "step": _rel(self.step, here),
            "step_absolute": os.path.abspath(self.step),
            "settings": self.settings.to_dict(),
        }
        if self.output:
            d["output"] = _rel(self.output, here)
        return d

    @classmethod
    def from_dict(cls, d: dict, project_path: str, base: Settings | None = None) -> "Project":
        if not isinstance(d, dict) or d.get("format") != FORMAT:
            raise ValueError("not a VectorJoint project file")
        if int(d.get("version", 1)) > VERSION:
            raise ValueError("this project was saved by a newer version of VectorJoint")
        here = os.path.dirname(os.path.abspath(project_path))
        rel = _native(d.get("step") or "")
        absolute = d.get("step_absolute") or ""
        step = os.path.normpath(os.path.join(here, rel)) if rel else absolute
        if not os.path.exists(step) and absolute and os.path.exists(absolute):
            step = absolute
        out = _native(d.get("output") or "")
        return cls(step=step,
                   settings=Settings.from_dict(d.get("settings") or {}, base),
                   output=os.path.normpath(os.path.join(here, out)) if out else "")

    def save(self, path: str):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(path), f, indent=2)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: str, base: Settings | None = None) -> "Project":
        """Read a project. Raises ``IOError`` with a readable message on any problem.
        The linked STEP file may be missing: check ``os.path.exists(project.step)``.
        Settings missing from the file come from ``base`` (see ``Settings.from_dict``)."""
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            return cls.from_dict(d, path, base)
        except (OSError, ValueError, TypeError) as e:
            raise IOError(f"Could not open {os.path.basename(path)}: {e}") from e


def _rel(path: str, start: str) -> str:
    """``path`` relative to ``start``, always with ``/``, so a project made on Windows opens on
    a Mac or Linux and vice versa."""
    try:
        return os.path.relpath(os.path.abspath(path), start).replace(os.sep, "/")
    except ValueError:  # different drive on Windows
        return os.path.abspath(path)


def _native(rel: str) -> str:
    """A relative path from a project file, with this system's separator (a ``\\`` from a
    hand-edited file is read as ``/`` too)."""
    if os.path.isabs(rel) or re.match(r"^[A-Za-z]:[\\/]", rel):
        return rel
    return rel.replace("\\", "/").replace("/", os.sep)
