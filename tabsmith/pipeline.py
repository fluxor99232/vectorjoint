"""STEP -> plates -> joints -> flat parts -> sheets -> files, with stage caching."""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field

from . import joints as J
from .flatten import Part2D, flatten
from .layout import Sheet, layout, place_label
from .plates import Plate, analyse_solid, auto_name
from .settings import Settings
from .stepio import read_step

# settings that only affect a given stage (anything else re-runs the joints)
FLATTEN_KEYS = {"kerf", "kerf_in", "kerf_table"}
LAYOUT_KEYS = {"sheet_width", "sheet_height", "spacing", "margin", "allow_rotation",
               "group_by_thickness", "labels", "label_height"}
OUTPUT_KEYS = {"draw_sheet_outline", "output_format", "file_per_sheet"}


@dataclass
class Result:
    path: str = ""
    plates: list = field(default_factory=list)
    skipped: list = field(default_factory=list)      # (name, reason)
    joints: list = field(default_factory=list)
    corners: list = field(default_factory=list)
    parts: list = field(default_factory=list)        # Part2D
    sheets: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    info: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)


def _joint_relevant(s: Settings) -> dict:
    d = s.to_dict()
    d["part_overrides"] = {k: v.get("priority", 0) for k, v in d["part_overrides"].items()}
    for k in FLATTEN_KEYS | LAYOUT_KEYS | OUTPUT_KEYS:
        d.pop(k, None)
    return d


def _layout_relevant(s: Settings) -> dict:
    d = {k: getattr(s, k) for k in LAYOUT_KEYS}
    d["parts"] = {k: (v.include, v.quantity) for k, v in s.part_overrides.items()}
    return d


class Pipeline:
    def __init__(self):
        self.path = None
        self.solids = None
        self.result = Result()
        self._joint_key = None
        self._flat_key = None
        self._layout_key = None
        self.joint_version = 0   # bumps whenever the 3D joints were rebuilt

    def load(self, path: str):
        t = time.time()
        self.path = path
        self.solids = read_step(path)
        self._joint_key = self._flat_key = self._layout_key = None
        self.joint_version += 1
        self.result = Result(path=path)
        self.result.timings["read"] = time.time() - t

    def run(self, settings: Settings, progress=None) -> Result:
        if self.solids is None:
            raise RuntimeError("no file loaded")
        res = self.result
        s = settings
        jk = repr(_joint_relevant(s))
        fk = (jk, s.kerf_in, s.kerf_table, s.kerf)
        lk = (fk, repr(_layout_relevant(s)))

        if jk != self._joint_key:
            t = time.time()
            if progress:
                progress("Recognising plates", 0.05)
            plates, skipped, generic = [], [], set()
            tol = s.thickness_tolerance
            for ns in self.solids:
                p, why = analyse_solid(len(plates), ns.name, ns.shape, tol)
                if p is None:
                    skipped.append((ns.name, why))
                else:
                    if getattr(ns, "generic", False):
                        generic.add(p.index)
                    plates.append(p)
            auto_name(plates, generic)
            jr = J.build(plates, s, progress)
            res.plates, res.skipped = plates, skipped
            res.joints, res.corners = jr.joints, jr.corners
            res.warnings = list(jr.warnings)
            res.info = list(jr.info)
            for name, why in skipped:
                res.warnings.append(f"skipped '{name}': {why}")
            self._joint_key = jk
            self._flat_key = None
            self.joint_version += 1
            res.timings["joints"] = time.time() - t

        if fk != self._flat_key:
            t = time.time()
            if progress:
                progress("Flattening parts", 0.85)
            res.parts = []
            for p in res.plates:
                part = flatten(p, s.kerf_for(p.thickness))
                res.parts.append(part)
            self._flat_key = fk
            self._layout_key = None
            res.timings["flatten"] = time.time() - t

        if lk != self._layout_key:
            t = time.time()
            if progress:
                progress("Laying out sheets", 0.95)
            todo: list[Part2D] = []
            for part in res.parts:
                po = s.part(part.name)
                if not po.include:
                    continue
                for c in range(max(1, po.quantity)):
                    cp = copy.copy(part)
                    cp.copy = c + 1
                    todo.append(cp)
            sheets, lw = layout(todo, s)
            if s.labels:
                for sh in sheets:
                    for pl in sh.parts:
                        place_label(pl, pl.part.name, s.label_height)
            res.sheets = sheets
            res.layout_warnings = lw
            self._layout_key = lk
            res.timings["layout"] = time.time() - t
        return res

    def all_warnings(self) -> list[str]:
        r = self.result
        out = list(r.warnings)
        for p in r.plates:
            out += [f"{p.name}: {w}" for w in p.warnings]
        for part in r.parts:
            out += [f"{part.name}: {w}" for w in part.warnings]
        for jt in r.joints:
            out += [f"{jt.key}: {n}" for n in jt.notes]
        out += getattr(r, "layout_warnings", [])
        return out


def process(path: str, settings: Settings, out_base: str | None = None, progress=None):
    """One-shot helper used by the CLI and tests."""
    from .export import export_all
    pl = Pipeline()
    pl.load(path)
    res = pl.run(settings, progress)
    files = []
    if out_base:
        files = export_all(res.sheets, out_base, settings)
    return pl, res, files
