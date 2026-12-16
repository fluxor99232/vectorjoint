"""Example designs that ship with VectorJoint (File ▸ Open Example).

Each example is a STEP file in ``examples/`` (generated from
``tests/models.py``: ``python -m tests.models examples``) plus the settings it
is meant to be opened with. Opening one copies it into a folder the user can
write to, as a project (``.vectorjoint``), so exports land next to it."""
from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass, field

from .project import EXTENSION, FORMAT, VERSION
from .settings import Settings


@dataclass(frozen=True)
class Example:
    stem: str                 # examples/<stem>.step
    title: str                # menu text
    about: str                # tooltip
    settings: dict = field(default_factory=dict)    # Settings.from_dict overrides


EXAMPLES = [
    Example("butt_box", "Open box (3 mm, laser)",
            "Five plates that stop at each other's faces: finger joints all round "
            "and a round finger hole."),
    Example("shelf", "Shelf with tabs and slots (6 mm)",
            "Sides, top, bottom, a fixed shelf, a divider and a back: finger joints at the corners, "
            "tabs and slots where the shelf and divider meet a face."),
    Example("cabinet", "Cabinet with hidden dados (18 mm, CNC)",
            "The shelf in 18 mm board on the CNC router: the shelf, divider and back sit in hidden "
            "dados (T-joints: Hidden dado), with T-bone corner reliefs.",
            {"cnc": {"t_joints": "dado", "relief": "tbone"}}),
    Example("pocket_box", "Box with pockets (18 mm, CNC)",
            "Pockets on the CNC: a round grip recess, a square pocket, overlapping pockets on both "
            "faces of the bottom (sides A and B), and one open to an edge (not supported yet: listed "
            "in Issues).",
            {"cnc": {"relief_corners": "all"}}),
    Example("two_piece_box", "Two-piece bottom (dovetail keys)",
            "The open box with its bottom made of two pieces meeting in the middle: dovetail keys "
            "join them like puzzle pieces, clear of the finger joints at both ends."),
    Example("table_top", "Table top from three boards (18 mm, CNC)",
            "Three 18 mm boards meeting edge to edge: dovetail keys rounded by the tool, kept clear "
            "of the hole on one seam."),
    Example("egg_crate", "Egg crate (cross-halving)",
            "Dividers crossing each other: halving slots from opposite edges."),
    Example("dividers_raised", "Raised bottom through dividers (split, shared slots)",
            "A bottom 40 mm up passes right through two crossing dividers, so they're cut into upper "
            "and lower halves. Split joints: Shared slots, so each half has a short tab in every slot.",
            {"split_style": "shared"}),
    Example("slant_tray", "Tray with a 45° front (angled fingers)",
            "The front leans outwards at 45°. Everything is still cut square to the sheet: the "
            "slots for the slanted fingers are wider and the shoulders set back. Angled fingers: "
            "Fill the slot (a corner sticks out under the tray) or Flush."),
    Example("slant_rest", "Book rest (angled tabs and slots)",
            "A board leaning back at 45° stands in slots in the bottom; its tabs are cut square, "
            "so the slots are wider than the board is thick."),
    Example("mixed_box", "Two thicknesses (6 mm bottom, 3 mm walls)",
            "Each thickness gets its own sheets and files."),
]


def examples_dir() -> str:
    """Where the example STEP files are: bundled with the app, or the repo's examples/."""
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "examples")
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")


def available() -> list[Example]:
    d = examples_dir()
    return [e for e in EXAMPLES if os.path.exists(os.path.join(d, e.stem + ".step"))]


def default_target() -> str:
    """``VectorJoint Examples`` in the user's Documents folder (wherever the system keeps it:
    on Windows it may be in OneDrive)."""
    docs = ""
    try:
        from PySide6.QtCore import QStandardPaths
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    except Exception:  # pragma: no cover
        pass
    return os.path.join(docs or os.path.join(os.path.expanduser("~"), "Documents"), "VectorJoint Examples")


def install(example: Example, target: str | None = None, base: Settings | None = None) -> str:
    """Copy an example into ``target``/<stem>/ and return its project file.

    An existing copy is kept as it is (the user may have changed it); only a
    missing STEP or project file is written again."""
    folder = os.path.join(target or default_target(), example.stem)
    os.makedirs(folder, exist_ok=True)
    step = os.path.join(folder, example.stem + ".step")
    if not os.path.exists(step):
        shutil.copyfile(os.path.join(examples_dir(), example.stem + ".step"), step)
    project = os.path.join(folder, example.stem + EXTENSION)
    if not os.path.exists(project):
        settings = Settings.from_dict(example.settings, base)
        with open(project, "w", encoding="utf-8") as f:
            json.dump({"format": FORMAT, "version": VERSION, "step": os.path.basename(step),
                       "settings": settings.to_dict()}, f, indent=2)
    return project
