"""Command line: ``vectorjoint design.step [-o out.svg] [--watch]``.

Settings come from ``design.vectorjoint.json`` next to the STEP file (written by
the app), then command line options override them. A VectorJoint project
(``design.vectorjoint``) can be given instead of the STEP file: its linked STEP
file, settings and output path are used."""
from __future__ import annotations

import argparse
import os
import sys
import time

from .project import Project, is_project_path
from .settings import Settings, sidecar_path


def build_parser():
    ap = argparse.ArgumentParser(prog="vectorjoint", description="Finger joints + flat layout from a STEP file")
    ap.add_argument("step", help="STEP file (.step / .stp) or VectorJoint project (.vectorjoint)")
    ap.add_argument("-o", "--output", help="output base path (default: the project's, or next to the STEP file)")
    ap.add_argument("-f", "--format", choices=["svg", "dxf", "both"], help="output format for both machines")
    ap.add_argument("--finger", type=float, help="finger width in mm (0 = auto)")
    ap.add_argument("--kerf", type=float, help="laser: compensate this kerf (mm) in VectorJoint instead of in the laser software")
    ap.add_argument("--clearance", type=float, help="extra gap per finger side in mm")
    ap.add_argument("--sheet", help="laser sheet size WxH in mm, e.g. 600x400 (H=0: unlimited)")
    ap.add_argument("--cnc-sheet", help="CNC sheet size WxH in mm, e.g. 2500x1250")
    ap.add_argument("--tool", type=float, help="CNC tool diameter in mm (minimum part spacing)")
    ap.add_argument("--cnc-above", type=float,
                    help="materials thicker than this (mm) are cut on the CNC router, unless the "
                         "design's settings choose otherwise per thickness")
    ap.add_argument("--no-labels", action="store_true")
    ap.add_argument("--no-extend", action="store_true", help="don't extend butt joints")
    ap.add_argument("--settings", help="settings JSON (default: the project's, or the sidecar next to the STEP)")
    ap.add_argument("--watch", action="store_true", help="re-export whenever the STEP file changes")
    ap.add_argument("--step", dest="export_step", action="store_true",
                    help="also write the finished parts as STEP: assembled, and one file per sheet")
    ap.add_argument("-q", "--quiet", action="store_true")
    return ap


def settings_from_args(a) -> Settings:
    project = getattr(a, "project", None)
    if a.settings or not project:
        sp = a.settings or sidecar_path(a.step)
        s = Settings.load(sp) if os.path.exists(sp) else Settings()
    else:
        s = project.settings
    if a.format:
        s.laser.output_format = s.cnc.output_format = a.format
    if a.finger is not None:
        s.finger_width = a.finger
    if a.kerf is not None:
        s.laser.kerf, s.laser.kerf_table, s.laser.kerf_in = a.kerf, "", "vectorjoint"
    if a.clearance is not None:
        s.clearance = a.clearance
    if a.sheet:
        s.laser.sheet_width, s.laser.sheet_height = _size(a.sheet)
    if a.cnc_sheet:
        s.cnc.sheet_width, s.cnc.sheet_height = _size(a.cnc_sheet)
    if a.tool is not None:
        s.cnc.tool_diameter = a.tool
    if a.cnc_above is not None:
        s.cnc_above = a.cnc_above
    if a.no_labels:
        s.laser.labels = s.cnc.labels = False
    if a.no_extend:
        s.extend_butt_joints = False
    return s


def _size(text):
    w, h = text.lower().split("x")
    return float(w), float(h)


def run_once(a) -> int:
    from .pipeline import process
    s = settings_from_args(a)
    project = getattr(a, "project", None)
    out = a.output or (project.out_base() if project else os.path.splitext(a.step)[0] + "_cut")
    t = time.time()
    pl, res, files = process(a.step, s, out)
    if a.export_step:
        from .export3d import export_step
        files += export_step(res.plates, res.sheets, out, s)
    if not a.quiet:
        print(f"{len(res.plates)} plates, {len(res.joints)} joints, "
              f"{len(res.sheets)} sheet(s) in {time.time() - t:.1f}s")
        kinds = {}
        for j in res.joints:
            kinds[j.kind] = kinds.get(j.kind, 0) + 1
        if kinds:
            print("  joints: " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items())))
        for w in pl.all_warnings():
            print("  warning:", w)
        for f in files:
            print("  wrote", f)
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    a.project = None
    if is_project_path(a.step):
        if not os.path.exists(a.step):
            print(f"no such file: {a.step}", file=sys.stderr)
            return 2
        try:
            a.project = Project.load(a.step)
        except IOError as e:
            print(e, file=sys.stderr)
            return 2
        a.step = a.project.step
    if not os.path.exists(a.step):
        print(f"no such file: {a.step}", file=sys.stderr)
        return 2
    if not a.watch:
        return run_once(a)
    print(f"watching {a.step} (ctrl-c to stop)")
    last = None
    while True:
        try:
            st = os.stat(a.step)
            sig = (st.st_mtime, st.st_size)
            if sig != last:
                time.sleep(0.5)  # let the exporter finish writing
                st2 = os.stat(a.step)
                if (st2.st_mtime, st2.st_size) == sig:
                    last = sig
                    try:
                        run_once(a)
                    except Exception as e:  # keep watching
                        print("  error:", e)
            time.sleep(1.0)
        except KeyboardInterrupt:
            return 0
        except FileNotFoundError:
            time.sleep(1.0)


if __name__ == "__main__":
    sys.exit(main())
