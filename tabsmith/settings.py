"""All user-facing options, plus per-joint / per-part overrides.

Settings are stored next to the design as ``<design>.tabsmith.json`` so that
re-exporting from Shapr3D keeps every tweak."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields


@dataclass
class JointOverride:
    kind: str = "auto"        # auto | fingers | tabs | halving | split | butt | none
    count: int = 0            # number of segments, 0 = automatic
    flip: bool = False        # swap which plate owns which segment
    halving_split: float = 0.5  # cross-halving: where along the joint the two slots meet (0..1)


@dataclass
class PartOverride:
    include: bool = True      # export this part
    priority: int = 0         # higher wins ownership of 3-way corners
    quantity: int = 1


@dataclass
class Settings:
    # --- plate detection
    thickness_tolerance: float = 0.05   # mm, two faces are "one thickness apart"
    extend_butt_joints: bool = True     # treat touching plates as overlapping (Shapr3D style)

    # --- joints
    finger_width: float = 0.0           # mm, 0 = auto (3 x thickness, min 6 mm)
    min_fingers: int = 3
    tab_width: float = 0.0              # T-joint tab width, 0 = same as finger width
    corner_owner: str = "largest"       # largest | priority  (who owns 3-way corner cubes)
    clearance: float = 0.0              # mm extra gap per side along each finger
    halving_split: float = 0.5

    # --- cutting
    kerf_in: str = "lightburn"          # lightburn: export true size, LightBurn's kerf offset does it
                                        # tabsmith: outlines are offset by half the kerf here
    kerf_table: str = "3: 0.1"          # kerf per material thickness, "thickness: kerf, ..."
    kerf: float = 0.1                   # mm, kerf for thicknesses not in the table

    # --- layout
    sheet_width: float = 750.0
    sheet_height: float = 460.0         # 0 = unlimited (one long sheet)
    spacing: float = 4.0
    margin: float = 5.0
    allow_rotation: bool = True
    group_by_thickness: bool = True

    # --- output
    labels: bool = True
    label_height: float = 5.0
    draw_sheet_outline: bool = False
    output_format: str = "svg"          # svg | dxf | both
    file_per_sheet: bool = False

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

    def kerf_for(self, thickness: float) -> float:
        """Kerf Tabsmith compensates for this material thickness (0 when LightBurn does it)."""
        if self.kerf_in != "tabsmith":
            return 0.0
        for t, k in parse_kerf_table(self.kerf_table).items():
            if abs(t - thickness) <= max(0.1, self.thickness_tolerance):
                return k
        return self.kerf

    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        # drop overrides that equal defaults to keep the sidecar tidy
        d["joint_overrides"] = {k: asdict(v) for k, v in self.joint_overrides.items() if v != JointOverride()}
        d["part_overrides"] = {k: asdict(v) for k, v in self.part_overrides.items() if v != PartOverride()}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        s = cls()
        names = {f.name for f in fields(cls)}
        for k, v in d.items():
            if k == "joint_overrides":
                s.joint_overrides = {kk: _dc(JointOverride, vv) for kk, vv in v.items()}
            elif k == "part_overrides":
                s.part_overrides = {kk: _dc(PartOverride, vv) for kk, vv in v.items()}
            elif k in names:
                setattr(s, k, type(getattr(s, k))(v))
        return s

    def save(self, path: str):
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.to_dict(), f, indent=2)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: str) -> "Settings":
        with open(path) as f:
            return cls.from_dict(json.load(f))


def _dc(kind, d):
    names = {f.name for f in fields(kind)}
    return kind(**{k: v for k, v in d.items() if k in names})


def sidecar_path(step_path: str) -> str:
    return os.path.splitext(step_path)[0] + ".tabsmith.json"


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
