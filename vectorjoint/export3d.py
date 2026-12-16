"""STEP export of the finished parts: joints cut, corner reliefs and pockets in.

* **Assembled**: every part where it is in the design (``<base>_assembled.step``),
  so it can be checked or rendered in a CAD program.
* **Sheets**: one file per sheet, named like the 2D files, with every part
  where it is on that sheet: lying on z = 0, side A (the side that faces up)
  up, in the sheet's coordinates (the same as the DXF), e.g. to build CAM
  toolpaths from 3D. Copies (quantity) are there as often as they're cut.

Parts are at their true size: kerf compensation only changes the 2D outlines.
CNC screw holes are drilled through the parts, so they're in both."""
from __future__ import annotations

import math
import os

import numpy as np
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

from .export import _old_exports, assembled_path, remove_old_files, sheet_file_stem, sheet_numbers
from .occ import cut_many, frame_trsf, transform, unify
from .stepio import write_step


def _included(settings, name: str) -> bool:
    return settings.part(name).include if hasattr(settings, "part") else True


def _drill(shape, points, axis, r, length):
    """Cut cylinders of radius r, ``length`` long, starting at each point along ``axis``."""
    if not points or r <= 0:
        return shape
    d = gp_Dir(*map(float, axis))
    tools = [BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*map(float, p)), d), r, length).Shape() for p in points]
    return unify(cut_many(shape, tools))


def _screw_radius(settings) -> float:
    cnc = getattr(settings, "cnc", None)
    return cnc.screw_diameter / 2 if cnc is not None and cnc.screws else 0.0


def assembled_shapes(plates, settings=None, sheets=()) -> list[tuple[str, object]]:
    """(name, shape) of every part that is cut, in place (with its screw holes)."""
    from .screws import screws_3d
    r = _screw_radius(settings)
    holes = screws_3d(sheets, plates) if r > 0 and sheets else {}
    out = []
    for p in plates:
        if p.shape is None or (settings is not None and not _included(settings, p.name)):
            continue
        shape = p.shape
        if holes.get(p.index):
            n = np.asarray(p.normal, float)
            h = p.thickness / 2 + 1
            shape = _drill(shape, [q - n * h for q in holes[p.index]], n, r, 2 * h)
        out.append((p.name, shape))
    return out


def on_sheet(plate, placed):
    """The plate's shape moved to where it lies on its sheet."""
    n = np.asarray(plate.normal, float)
    xd = np.asarray(plate.xdir, float)
    yd = np.cross(n, xd)
    shape = transform(plate.shape, frame_trsf(n * plate.mid, xd, yd, n))   # plate frame, mid plane at z = 0
    if getattr(placed.part, "flipped", False):
        # laid out bottom up: the part as seen from its other face (x -> -x, like the 2D part)
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0)), math.pi)
        shape = transform(shape, t)
    angle, dx, dy = placed.xform
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), angle)
    shape = transform(shape, t)
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(dx, dy, plate.thickness / 2))
    return transform(shape, t)


def sheet_shapes(sheet, plates, settings=None) -> list[tuple[str, object]]:
    by_index = {p.index: p for p in plates}
    r = _screw_radius(settings)
    out = []
    for pl in sheet.parts:
        p = by_index.get(pl.part.plate_index)
        if p is None or p.shape is None:
            continue
        name = pl.part.name
        if getattr(pl.part, "copy", 1) > 1:
            name += f" ({pl.part.copy})"
        shape = on_sheet(p, pl)
        if r > 0 and pl.screws:
            shape = _drill(shape, [(x, y, -1.0) for x, y in pl.screws], (0, 0, 1), r, p.thickness + 2)
        out.append((name, shape))
    return out


def export_step(plates, sheets, base_path: str, settings, assembled: bool = True,
                per_sheet: bool = True) -> list[str]:
    """Write the assembled model and/or one STEP file per sheet; returns the paths.
    Writing the sheet files removes sheet STEP files of an earlier export to the
    same base first (sheets that no longer exist)."""
    base, _ = os.path.splitext(base_path)
    written = []
    if os.path.dirname(base):
        os.makedirs(os.path.dirname(base), exist_ok=True)
    if per_sheet:
        remove_old_files(_old_exports(base, ("step",)))     # first: on failure nothing is written
    if assembled:
        parts = assembled_shapes(plates, settings, sheets)
        if parts:
            p = assembled_path(base)
            write_step(parts, p)
            written.append(p)
    if per_sheet:
        nums = sheet_numbers(sheets)
        for sh in sheets:
            n, total = nums[sh.index]
            shapes = sheet_shapes(sh, plates, settings)
            if shapes:
                p = sheet_file_stem(sh, n, total, base, settings) + ".step"
                write_step(shapes, p)
                written.append(p)
    return written
