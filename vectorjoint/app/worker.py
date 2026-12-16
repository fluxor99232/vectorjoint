"""Background worker: all OpenCascade work happens off the UI thread."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QObject, Signal, Slot

from ..export import sheet_numbers
from ..layout import normalise, sheet_usage
from ..mesh import tessellate
from ..pipeline import Pipeline
from ..settings import Settings, material_key


class Worker(QObject):
    loaded = Signal(str, int)          # path, number of solids
    progress = Signal(str, float)
    done = Signal(object)              # payload dict
    failed = Signal(str)
    exported = Signal(object, str)     # STEP export: paths written, error ("" when it worked)

    def __init__(self):
        super().__init__()
        self.pipeline = Pipeline()
        self._mesh_key = None
        self._meshes = None
        self._joint_meshes = None

    @Slot(str)
    def load(self, path):
        try:
            self.progress.emit("Reading the model", 0.02)
            self.pipeline.load(path)
            self._mesh_key = None
            self.loaded.emit(path, len(self.pipeline.solids))
        except Exception as e:
            self.failed.emit(f"Could not read {path}:\n{e}")

    def _screw_meshes(self, res, s):
        """[(plate index, Mesh, colour)]: the screw holes for the 3D preview."""
        if not s.cnc.screws:
            return []
        from ..mesh import cylinders
        from ..screws import screws_3d
        pos = {p.index: i for i, p in enumerate(res.plates)}       # the viewer's item order
        out = []
        for idx, pts in screws_3d(res.sheets, res.plates).items():
            p = res.plates[pos[idx]]
            h = p.thickness / 2 + 0.3            # stick out a little, so they show on both faces
            out.append((pos[idx], cylinders(pts, p.normal, s.cnc.screw_diameter / 2, -h, h), s.cnc.drill_color))
        return out

    @Slot(str, object, bool, bool)
    def export_step(self, base, settings_dict, assembled=True, per_sheet=True):
        """Write the finished parts as STEP (assembled and/or one file per sheet), from the last run."""
        try:
            from ..export3d import export_step
            res = self.pipeline.result
            if res is None or not res.plates:
                raise RuntimeError("nothing to export yet")
            self.progress.emit("Writing STEP files", 0.5)
            files = export_step(res.plates, res.sheets, base, Settings.from_dict(settings_dict), assembled, per_sheet)
            self.exported.emit(files, "")
        except Exception as e:
            self.exported.emit([], str(e) or type(e).__name__)

    @Slot(object)
    def run(self, settings_dict):
        try:
            s = Settings.from_dict(settings_dict)
            res = self.pipeline.run(s, lambda m, f: self.progress.emit(m, f))
            key = self.pipeline.joint_version
            if key != self._mesh_key or self._meshes is None:
                self.progress.emit("Building preview", 0.97)
                self._meshes = [(p.name, tessellate(p.shape)) for p in res.plates]
                self._joint_meshes = {j.key: tessellate(j.region) for j in res.joints}
                self._mesh_key = key
            sizes = {}
            for part in res.parts:
                if part.outer:
                    _, _, w, h = normalise(part)
                    sizes[part.plate_index] = (w, h)
            materials = {}
            for p in res.plates:
                m = materials.setdefault(material_key(p.thickness), {
                    "key": material_key(p.thickness), "thickness": p.thickness, "parts": 0, "sheets": 0,
                    "process": s.process_for(p.thickness), "auto_process": s.auto_process(p.thickness),
                    "chosen": material_key(p.thickness) in s.materials})
                m["parts"] += 1
            for sh in res.sheets:
                m = materials.get(material_key(sh.thickness))
                if m:
                    m["sheets"] += 1
            nums = sheet_numbers(res.sheets)
            payload = {
                "materials": sorted(materials.values(), key=lambda m: m["thickness"]),
                "path": res.path,
                "plates": [{"index": p.index, "name": p.name, "thickness": p.thickness,
                            "size": sizes.get(p.index), "warnings": list(p.warnings)} for p in res.plates],
                "skipped": list(res.skipped),
                "joints": [{"key": j.key, "a": j.a, "b": j.b,
                            "kind": "split_shared" if j.kind == "split" and j.split_style == "shared" else j.kind,
                            "auto_kind": j.auto_kind,
                            "count": len(j.segments), "length": j.length, "notes": list(j.notes),
                            "name_a": res.plates[j.a].name, "name_b": res.plates[j.b].name}
                           for j in res.joints],
                "meshes": self._meshes,
                "screws": self._screw_meshes(res, s),
                "joint_meshes": self._joint_meshes,
                "sheets": res.sheets,
                "sheet_info": [{"index": sh.index, "process": sh.process, "thickness": sh.thickness,
                                "width": sh.width, "height": sh.height, "parts": len(sh.parts),
                                "used": sheet_usage(sh), "n": nums[sh.index][0], "total": nums[sh.index][1]}
                               for sh in res.sheets],
                "warnings": self.pipeline.all_warnings(),
                "settings": settings_dict,
            }
            self.done.emit(payload)
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")
