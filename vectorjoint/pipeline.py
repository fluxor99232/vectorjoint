"""STEP -> plates -> joints -> flat parts -> sheets -> files, with stage caching."""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field

from . import joints as J
from . import relief as R
from . import pockets as P
from .flatten import Part2D, flatten, pocket_floors, section_faces
from .layout import Sheet, layout, place_label
from .plates import Plate, analyse_solid, auto_name
from .screws import add_screws
from .settings import PROCESS_NAMES, PROCESSES, Settings
from .stepio import read_step

# Settings that only affect a later stage; anything else re-runs the joints.
# Which machine cuts a material, and all per-machine settings (kerf, sheets,
# output), never change the 3D joints.
MACHINE_KEYS = {"cnc_above", "materials", "laser", "cnc"}
EXPORT_KEYS = {"export_cut_files", "export_assembled", "export_sheet_models", "replace_files"}  # only at export
FLATTEN_KEYS = {"kerf", "kerf_in", "kerf_table"}                 # per machine
RELIEF_KEYS = {"relief", "relief_corners", "tool_diameter"}      # CNC: change the 3D parts
OUTPUT_KEYS = {"draw_sheet_outline", "output_format", "sheet_info", "cut_color", "engrave_color",
               "outline_color", "info_color", "inside_color", "inside_layer", "drill_color", "pocket_color"}                # per machine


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
    for k in MACHINE_KEYS | EXPORT_KEYS:
        d.pop(k, None)
    return d


def _dado_relevant(s: Settings) -> str:
    # dados depend on which plates are CNC-cut, the depth and the tool (narrow grooves fall back
    # to tabs); only when dados are in use, so other machine settings never redo the joints
    if s.cnc.t_joints != "dado" and not any(o.kind == "dado" for o in s.joint_overrides.values()):
        return ""
    return repr((s.cnc.t_joints, s.cnc.dado_depth, s.cnc.dado_setback, s.cnc.tool_diameter, s.cnc_above, s.materials))


def _relief_relevant(s: Settings, plates) -> tuple:
    # reliefs depend on which plates are CNC-cut and on the CNC tool and relief settings
    return (repr({k: getattr(s.cnc, k) for k in RELIEF_KEYS}),
            tuple(s.process_for(p.thickness) for p in plates))


def _flatten_relevant(s: Settings, plates) -> tuple:
    # kerf depends on the laser's kerf settings and on which plates are laser-cut
    return (repr({k: getattr(s.laser, k) for k in FLATTEN_KEYS}),
            tuple(s.process_for(p.thickness) for p in plates))


def _layout_relevant(s: Settings) -> dict:
    d = {}
    for proc in PROCESSES:
        m = s.machine(proc).__dict__
        d[proc] = {k: v for k, v in m.items() if k not in FLATTEN_KEYS | OUTPUT_KEYS}
    d["parts"] = {k: (v.include, v.quantity) for k, v in s.part_overrides.items()}
    return d


class Pipeline:
    def __init__(self):
        self.path = None
        self.solids = None
        self.result = Result()
        self._joint_key = None
        self._relief_key = None
        self._flat_key = None
        self._layout_key = None
        self.joint_version = 0   # bumps whenever the 3D parts changed (joints or reliefs): meshes are stale
        self.joint_builds = 0    # how often the joint stage ran

    def load(self, path: str):
        t = time.time()
        self.path = path
        self.solids = read_step(path)
        self._joint_key = self._relief_key = self._flat_key = self._layout_key = None
        self.joint_version += 1
        self.result = Result(path=path)
        self.result.timings["read"] = time.time() - t

    def _seam_relevant(self, s: Settings) -> str:
        # dovetail keys are rounded by the CNC tool or by the laser default: once the design
        # is known to have edge-to-edge seams, the tool and machine choice redo the joints
        if s.seam_joints != "dovetail" or not any(j.auto_kind == "dovetail" for j in self.result.joints):
            return ""
        return repr((s.cnc.tool_diameter, s.cnc_above, s.materials))

    def run(self, settings: Settings, progress=None) -> Result:
        if self.solids is None:
            raise RuntimeError("no file loaded")
        res = self.result
        s = settings
        jk = repr(_joint_relevant(s)) + _dado_relevant(s) + self._seam_relevant(s)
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
            for p in plates:
                p.jointed = p.shape            # before corner reliefs
            self.joint_builds += 1
            self._joint_key = jk
            self._relief_key = None
            res.timings["joints"] = time.time() - t

        rk = (jk, _relief_relevant(s, res.plates))
        if rk != self._relief_key:
            t = time.time()
            res.relief_notes = []
            regions = [j.region for j in res.joints] + [c.region for c in res.corners]
            for p in res.plates:
                p.shape = p.jointed
                p.pockets = []
                floors = pocket_floors(p)
                notes = []
                if floors:
                    dados = [j.region for j in res.joints if j.kind == "dado" and j.dado[0] == p.index]
                    ok, notes = P.check_floors(p, floors, section_faces(p), regions, dados=dados)
                    if ok and s.process_for(p.thickness) != "cnc":
                        notes.append(f"{len(ok)} pocket{'s' if len(ok) != 1 else ''} left out: the laser "
                                     "only cuts through. Cut this material on the CNC to get them.")
                        ok = []
                    p.pockets = ok
                res.relief_notes += [f"{p.name}: {n}" for n in notes]
                if s.process_for(p.thickness) != "cnc" or s.cnc.relief == "none":
                    continue
                if progress:
                    progress(f"Corner reliefs: {p.name}", 0.8)
                try:
                    p.shape, notes = R.add_reliefs(p, regions, s.cnc.tool_diameter, s.cnc.relief,
                                                   s.cnc.relief_corners, tol=0.3 + s.clearance,
                                                   pockets=p.pockets)
                    if p.pockets:
                        p.pockets = P.match(pocket_floors(p), p.pockets)
                except Exception as e:  # keep the part without reliefs
                    p.shape = p.jointed
                    notes = [f"corner reliefs failed ({e})"]
                res.relief_notes += [f"{p.name}: {n}" for n in notes]
            self._relief_key = rk
            self._flat_key = None
            self.joint_version += 1
            res.timings["reliefs"] = time.time() - t

        fk = (rk, _flatten_relevant(s, res.plates))
        lk = (fk, repr(_layout_relevant(s)))
        if fk != self._flat_key:
            t = time.time()
            if progress:
                progress("Flattening parts", 0.85)
            res.parts = []
            for p in res.plates:
                part = flatten(p, s.kerf_for(p.thickness), p.pockets)
                if s.process_for(p.thickness) == "cnc" and s.cnc.tool_diameter > 0:
                    self._check_reach(p, part, s.cnc.tool_diameter)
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
            sheets, lw = [], []
            for proc in PROCESSES:
                group = [p for p in todo if s.process_for(p.thickness) == proc]
                if not group:
                    continue
                m = s.machine(proc)
                psheets, pw = layout(group, m.layout_view() if proc == "cnc" else m)
                lw += [f"{PROCESS_NAMES[proc]}: {w}" for w in pw]
                for sh in psheets:
                    sh.process = proc
                    if m.labels:
                        for pl in sh.parts:
                            place_label(pl, pl.part.name, m.label_height)
                sheets += psheets
            for i, sh in enumerate(sheets):
                sh.index = i
                for pl in sh.parts:
                    pl.sheet = i
            if any(sh.process == "cnc" for sh in sheets) and s.cnc.tool_diameter > 0 and s.cnc.relief == "none":
                lw.append(f"CNC: corner reliefs are off, so inside corners come out rounded by the "
                          f"{s.cnc.tool_diameter:g} mm tool and fingers and slots won't close fully.")
            if s.cnc.screws:
                lw += add_screws(sheets, s)
            res.sheets = sheets
            res.layout_warnings = lw
            self._layout_key = lk
            res.timings["layout"] = time.time() - t
        return res

    def _check_reach(self, plate, part, tool):
        """Report (and keep for the preview) cutouts the CNC tool can't reach."""
        from .flatten import section_faces
        try:
            bad = R.unreachable(section_faces(plate), tool)
        except Exception as e:
            part.warnings.append(f"couldn't check whether the {tool:g} mm tool reaches everywhere ({e})")
            return
        part.uncut = R.loops_of(bad)
        msgs = [R.describe_unreachable(f, plate, self.result.joints, self.result.plates, tool) for f in bad[:5]]
        if len(bad) > 5:
            msgs.append(f"... and {len(bad) - 5} more areas the tool can't reach")
        pmsgs = []
        for fl in plate.pockets:
            try:
                pb = R.unreachable_in(fl.face, tool, section_faces(plate))
            except Exception as e:
                pmsgs.append(f"couldn't check whether the {tool:g} mm tool reaches all of a pocket ({e})")
                continue
            part.uncut += R.loops_of(pb)
            pmsgs += [R.describe_unreachable_pocket(f, fl, tool) for f in pb]
        part.warnings += msgs + pmsgs[:5]
        if part.flipped:
            from .flatten import mirror_loop
            part.uncut = [mirror_loop(lp, True) for lp in part.uncut]

    def all_warnings(self) -> list[str]:
        r = self.result
        out = list(r.warnings) + list(getattr(r, "relief_notes", []))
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
