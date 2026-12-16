"""All user-facing options, plus per-joint / per-part / per-material overrides.

Settings are stored next to the design as ``<design>.vectorjoint.json`` so that
re-exporting it from the CAD program keeps every tweak.

Each material thickness is cut on one machine, the laser or the CNC router
(``Settings.process_for``). Joint settings are shared, because one joint can
connect a laser part with a CNC part. Cutting, layout and output settings are
kept per machine in ``Settings.laser`` and ``Settings.cnc``."""
from __future__ import annotations

import copy
import json
import os
from dataclasses import asdict, dataclass, field, fields, replace

PROCESSES = ("laser", "cnc")
PROCESS_NAMES = {"laser": "Laser", "cnc": "CNC"}


@dataclass
class JointOverride:
    kind: str = "auto"        # auto | fingers | tabs | dado | halving | split | split_shared | dovetail | butt | none
    count: int = 0            # number of segments, 0 = automatic
    flip: bool = False        # swap which plate owns which segment
    halving_split: float = 0.5  # cross-halving: where along the joint the two slots meet (0..1)


@dataclass
class PartOverride:
    include: bool = True      # export this part
    priority: int = 0         # higher wins ownership of 3-way corners
    quantity: int = 1


@dataclass
class MachineSettings:
    """Layout and output settings that every machine has."""
    # --- layout
    sheet_width: float = 750.0
    sheet_height: float = 460.0         # 0 = unlimited (one long sheet)
    spacing: float = 4.0
    margin: float = 5.0
    allow_rotation: bool = True
    group_by_thickness: bool = True

    # --- output (one file per sheet)
    labels: bool = True
    label_height: float = 5.0
    draw_sheet_outline: bool = False
    sheet_info: bool = False            # a line of text above each sheet, on its own layer
    output_format: str = "svg"          # svg | dxf | both

    # --- colours of the layers in the cut files
    cut_color: str = "#ff0000"          # outlines (CNC: outside of parts)
    engrave_color: str = "#0000ff"      # part names
    outline_color: str = "#a0a0a0"      # sheet outline
    info_color: str = "#00a000"         # sheet info text


@dataclass
class LaserSettings(MachineSettings):
    # --- cutting
    kerf_in: str = "software"           # software: export true size, the laser software offsets the kerf
                                        # vectorjoint: outlines are offset by half the kerf here
    kerf_table: str = "3: 0.1"          # kerf per material thickness, "thickness: kerf, ..."
    kerf: float = 0.1                   # mm, kerf for thicknesses not in the table

    def kerf_for(self, thickness: float, tolerance: float = 0.05) -> float:
        """Kerf VectorJoint compensates for this material thickness (0 when the laser software does it)."""
        if self.kerf_in != "vectorjoint":
            return 0.0
        for t, k in parse_kerf_table(self.kerf_table).items():
            if abs(t - thickness) <= max(0.1, tolerance):
                return k
        return self.kerf


@dataclass
class CncSettings(MachineSettings):
    # --- joints
    t_joints: str = "tabs"              # T-joints into CNC parts: tabs (through slots) | dado (groove)
    dado_depth: float = 33.0            # % of the grooved part's thickness
    dado_setback: float = 10.0          # mm the tongue stops short of each end of the joint (hidden dado)

    # --- cutting
    tool_diameter: float = 6.0          # mm, end mill; parts are never closer than this
    inside_layer: bool = True           # inside cuts (holes, slots) on their own layer CUT_INSIDE
    inside_color: str = "#ff8000"       # colour of that layer
    relief: str = "dogbone"             # inside-corner reliefs: dogbone | tbone | none
    relief_corners: str = "joints"      # joints: only corners at joints | all: every inside corner
    # --- screw holes: drilled first, sheet screwed to the spoilboard through them
    screws: bool = False
    screw_diameter: float = 4.0         # mm, drill
    screw_margin: float = 8.0           # mm, from the hole's edge to any cut
    screw_reach: float = 300.0          # mm, no point of a part farther than this from a screw (min. 2 per part)
    drill_color: str = "#ff00ff"        # layer DRILL
    pocket_color: str = "#00a0c0"       # layers POCKET_A_<depth>mm / POCKET_B_<depth>mm

    # CNC sheets are bigger, need room for the tool, and go to CAM software as DXF
    sheet_width: float = 2500.0
    sheet_height: float = 1250.0
    spacing: float = 10.0
    margin: float = 10.0
    labels: bool = False
    output_format: str = "dxf"

    def layout_view(self) -> "CncSettings":
        """These settings as the layout uses them: spacing at least one tool diameter."""
        return replace(self, spacing=max(self.spacing, self.tool_diameter))


@dataclass
class Settings:
    # --- plate detection
    thickness_tolerance: float = 0.05   # mm, two faces are "one thickness apart"
    extend_butt_joints: bool = True     # treat touching plates as overlapping (plates modelled butting)

    # --- joints (shared by both machines)
    finger_width: float = 0.0           # mm, 0 = auto (3 x thickness, min 6 mm)
    min_fingers: int = 3
    tab_width: float = 0.0              # T-joint tab width, 0 = same as finger width
    corner_owner: str = "largest"       # largest | priority  (who owns 3-way corner cubes)
    clearance: float = 0.0              # mm extra gap per side along each finger
    halving_split: float = 0.5
    split_style: str = "auto"           # split joints: alternate (whole tabs, alternating halves) | shared |
                                        # auto (alternate when each half gets 2+ tabs, else shared)
    angled_ends: str = "full"           # fingers/tabs of parts meeting at an angle: full (fill the slot,
                                        # a corner sticks out) | flush (nothing sticks out)
    seam_joints: str = "dovetail"       # coplanar plates meeting edge to edge: dovetail keys | none
    dovetail_style: str = "one_side"    # one_side: all keys on one part (straight edge on the other) | alternate
    dovetail_depth: float = 0.0         # how far a key reaches into the other part, mm; 0 = auto
    dovetail_width: float = 0.0         # width of a key's head, mm; 0 = auto (1.4 x depth)

    # --- machines
    cnc_above: float = 6.0              # materials thicker than this go to the CNC router by default
    laser: LaserSettings = field(default_factory=LaserSettings)
    cnc: CncSettings = field(default_factory=CncSettings)

    # --- what Run Export and Auto-Export write (the app; stored with the design)
    export_cut_files: bool = True       # SVG/DXF per sheet, in each machine's format
    export_assembled: bool = False      # the finished parts as one STEP file, assembled
    export_sheet_models: bool = False   # the finished parts as STEP, one file per sheet, laid out
    replace_files: bool = True          # replace the files of the last export (and remove old sheet
                                        # files); off: write a new numbered set (_v2, _v3, ...)

    materials: dict = field(default_factory=dict)         # material key -> "laser" | "cnc"
    joint_overrides: dict = field(default_factory=dict)   # key -> JointOverride
    part_overrides: dict = field(default_factory=dict)    # name -> PartOverride

    # ------------------------------------------------------------------
    def joint(self, key: str) -> JointOverride:
        return self.joint_overrides.get(key) or JointOverride()

    def part(self, name: str) -> PartOverride:
        return self.part_overrides.get(name) or PartOverride()

    def finger_for(self, thickness: float) -> float:
        if self.finger_width > 0:
            return self.finger_width
        return max(6.0, 3.0 * thickness)

    def tab_for(self, thickness: float) -> float:
        return self.tab_width if self.tab_width > 0 else self.finger_for(thickness)

    # --- materials and machines
    def auto_process(self, thickness: float) -> str:
        # within the thickness tolerance counts as equal: a 6.02 mm plate is "6 mm"
        return "cnc" if thickness > self.cnc_above + max(self.thickness_tolerance, 1e-6) else "laser"

    def process_for(self, thickness: float) -> str:
        """Which machine cuts this material thickness: the user's choice, else by threshold."""
        p = self.materials.get(material_key(thickness))
        return p if p in PROCESSES else self.auto_process(thickness)

    def machine(self, process: str) -> MachineSettings:
        return self.cnc if process == "cnc" else self.laser

    def kerf_for(self, thickness: float) -> float:
        """Kerf VectorJoint compensates for this material thickness (0 on the CNC router,
        where the CAM software offsets the tool path)."""
        if self.process_for(thickness) != "laser":
            return 0.0
        return self.laser.kerf_for(thickness, self.thickness_tolerance)

    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        # drop overrides that equal defaults to keep the sidecar tidy
        d["joint_overrides"] = {k: asdict(v) for k, v in self.joint_overrides.items() if v != JointOverride()}
        d["part_overrides"] = {k: asdict(v) for k, v in self.part_overrides.items() if v != PartOverride()}
        d["materials"] = {k: v for k, v in self.materials.items() if v in PROCESSES}
        return d

    @classmethod
    def from_dict(cls, d: dict, base: "Settings | None" = None) -> "Settings":
        """Settings from a sidecar/project dict. Values missing from ``d`` come from
        ``base`` (e.g. the user's defaults), else the built-in defaults.

        Files written before the laser/CNC split kept the layout, output and kerf
        settings at the top level; those are read as laser settings."""
        s = copy.deepcopy(base) if base is not None else cls()
        names = {f.name for f in fields(cls)}
        laser_names = {f.name for f in fields(LaserSettings)}
        for k, v in d.items():
            if k == "joint_overrides":
                s.joint_overrides = {kk: _dc(JointOverride, vv) for kk, vv in v.items()}
            elif k == "part_overrides":
                s.part_overrides = {kk: _dc(PartOverride, vv) for kk, vv in v.items()}
            elif k == "materials":
                s.materials = {str(kk): vv for kk, vv in (v or {}).items() if vv in PROCESSES}
            elif k in ("laser", "cnc"):
                _update(getattr(s, k), v or {})
            elif k in names:
                setattr(s, k, type(getattr(s, k))(v))
            elif k in laser_names:          # older files
                _update(s.laser, {k: v})
        return s

    def save(self, path: str):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: str, base: "Settings | None" = None) -> "Settings":
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f), base)


def material_key(thickness: float) -> str:
    """How a material thickness is named in ``Settings.materials``: '3', '6.35'."""
    return f"{round(thickness, 2):g}"


def _update(obj, d: dict):
    names = {f.name for f in fields(obj)}
    for k, v in d.items():
        if k in names:
            setattr(obj, k, type(getattr(obj, k))(v))


def _dc(kind, d):
    names = {f.name for f in fields(kind)}
    return kind(**{k: v for k, v in d.items() if k in names})


def sidecar_path(step_path: str) -> str:
    return os.path.splitext(step_path)[0] + ".vectorjoint.json"


def parse_kerf_table(text: str) -> dict:
    """'3: 0.1, 6: 0.15' -> {3.0: 0.1, 6.0: 0.15}; junk entries are ignored."""
    out = {}
    for item in (text or "").replace(";", ",").split(","):
        if ":" not in item and "=" not in item:
            continue
        t, _, k = item.replace("=", ":").partition(":")
        try:
            out[float(t.strip().removesuffix("mm").strip())] = float(k.strip().removesuffix("mm").strip())
        except ValueError:
            pass
    return out
