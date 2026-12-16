"""DXF and SVG writers: one file per sheet.

Layers (DXF layer names, SVG group ids), each with a colour from the machine's
settings so laser and CAM software can map them:

* ``CUT``: every outline (laser). The CNC router splits it into ``CUT_OUTSIDE``
  (part outlines) and ``CUT_INSIDE`` (holes and slots), which CAM software
  cuts on different sides of the line.
* ``ENGRAVE``: part names, if labels are on.
* ``SHEET``: the sheet outline, if on.
* ``INFO``: a line of text above the sheet saying what it is, if on. For
  reference only; it lies outside the sheet.
"""
from __future__ import annotations

import math
import os
import re

from .layout import Sheet, sheet_usage
from .settings import PROCESS_NAMES
from .text import text_polylines

DEFAULT_COLORS = {"cut_color": "#ff0000", "engrave_color": "#0000ff",
                  "outline_color": "#a0a0a0", "info_color": "#00a000", "inside_color": "#ff8000",
                  "drill_color": "#ff00ff", "pocket_color": "#00a0c0"}


def layer_color(settings, name) -> str:
    """The configured colour of a layer ("cut_color", ...), validated, as #rrggbb."""
    return _color(settings, name)


def _color(settings, name):
    c = getattr(settings, name, None) or DEFAULT_COLORS.get(name) or getattr(settings, "cut_color", "#ff0000")
    c = c.strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
        c = DEFAULT_COLORS.get(name, "#ff0000")
    return c.lower()


def _rgb(hexcolor):
    return tuple(int(hexcolor[i:i + 2], 16) for i in (1, 3, 5))


def _label_polys(pl, settings):
    if not getattr(settings, "labels", False) or pl.label_size <= 0:
        return []
    return text_polylines(pl.part.name, pl.label_size, *pl.label_pos, angle=pl.label_angle)


def _is_circle(loop):
    if len(loop) != 2:
        return None
    (x0, y0, b0), (x1, y1, b1) = loop
    if abs(abs(b0) - 1) < 1e-6 and abs(abs(b1) - 1) < 1e-6 and b0 * b1 > 0:
        return ((x0 + x1) / 2, (y0 + y1) / 2, math.hypot(x1 - x0, y1 - y0) / 2)
    return None


def _cut_layers(sh, settings):
    """[(layer name, colour, loops)] for a sheet's cut lines."""
    if getattr(sh, "process", "laser") != "cnc" or not getattr(settings, "inside_layer", True):
        return [("CUT", _color(settings, "cut_color"), [lp for pl in sh.parts for lp in pl.loops])]
    outer, inner = [], []
    for pl in sh.parts:
        outer += pl.loops[:pl.outer_count]
        inner += pl.loops[pl.outer_count:]
    return [("CUT_OUTSIDE", _color(settings, "cut_color"), outer),
            ("CUT_INSIDE", _color(settings, "inside_color"), inner)]


def pocket_layer(side: str, depth: float) -> str:
    return f"POCKET_{side}_{_num(depth)}mm"


def _pocket_layers(sh):
    """[(layer name, loops)] for the sheet's pockets, by side and depth."""
    if getattr(sh, "process", "laser") != "cnc":
        return []
    groups: dict = {}
    for pl in sh.parts:
        for pk in getattr(pl, "pockets", []):
            groups.setdefault((pk.side, pk.depth), []).extend(pk.loops)
    return [(pocket_layer(side, depth), loops) for (side, depth), loops in sorted(groups.items())]


def _drill(sh, settings):
    """(radius, [(x, y)]) of the sheet's screw holes, or None when they're off."""
    if getattr(sh, "process", "laser") != "cnc" or not getattr(settings, "screws", False):
        return None
    return getattr(settings, "screw_diameter", 4.0) / 2, [c for pl in sh.parts for c in getattr(pl, "screws", [])]


# ---------------------------------------------------------------------------
# sheet numbering and descriptions

def sheet_numbers(sheets) -> dict:
    """sheet.index -> (n, N): numbered per machine and material thickness."""
    groups: dict = {}
    for sh in sheets:
        groups.setdefault((getattr(sh, "process", "laser"), sh.thickness), []).append(sh)
    out = {}
    for group in groups.values():
        for n, sh in enumerate(group, 1):
            out[sh.index] = (n, len(group))
    return out


def sheet_caption(sh, n, total) -> str:
    """'Laser · 3 mm · sheet 1 of 2 · 750 × 460 mm · 5 parts · 42 % used'"""
    return (f"{PROCESS_NAMES.get(getattr(sh, 'process', 'laser'), '')} · {sh.thickness:g} mm · "
            f"sheet {n} of {total} · {sh.width:.0f} × {sh.height:.0f} mm · "
            f"{len(sh.parts)} part{'s' if len(sh.parts) != 1 else ''} · {sheet_usage(sh) * 100:.0f} % used")


def _num(v) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".")


def sheet_file_stem(sh, n, total, base: str, settings) -> str:
    """base_laser_3mm_sheet1of2_750x460mm_5parts[_kerf0.1mm | _tool6mm]"""
    proc = getattr(sh, "process", "laser")
    stem = (f"{base}_{proc}_{_num(sh.thickness)}mm_sheet{n}of{total}_"
            f"{sh.width:.0f}x{sh.height:.0f}mm_{len(sh.parts)}part{'s' if len(sh.parts) != 1 else ''}")
    if proc == "cnc":
        tool = getattr(getattr(settings, "cnc", None), "tool_diameter", 0)
        if tool:
            stem += f"_tool{_num(tool)}mm"
    elif hasattr(settings, "kerf_for"):
        k = settings.kerf_for(sh.thickness)
        if k > 0:
            stem += f"_kerf{_num(k)}mm"
    return stem


def _old_exports(base: str, exts=("svg", "dxf", "step")) -> list[str]:
    """Sheet files an earlier export to the same base wrote (exactly our naming pattern),
    with one of the extensions ``exts``."""
    folder = os.path.dirname(base) or "."
    pat = re.compile(re.escape(os.path.basename(base)) +
                     r"_(laser|cnc)_[0-9.]+mm_sheet\d+of\d+_\d+x\d+mm_\d+parts?(_kerf[0-9.]+mm|_tool[0-9.]+mm)?"
                     r"\.(" + "|".join(map(re.escape, exts)) + r")$")
    try:
        return sorted(os.path.join(folder, f) for f in os.listdir(folder) if pat.fullmatch(f))
    except OSError:
        return []


CUT_EXTS = ("svg", "dxf")


def assembled_path(base: str) -> str:
    return f"{os.path.splitext(base)[0]}_assembled.step"


def existing_exports(base: str) -> list[str]:
    """Every file an earlier export to ``base`` left: cut files, sheet and assembled STEP files."""
    base = os.path.splitext(base)[0]
    found = _old_exports(base)
    if os.path.exists(assembled_path(base)):
        found.append(assembled_path(base))
    return found


def versioned_base(base: str) -> str:
    """``base`` if nothing was exported there yet, else the first free ``base_v2``, ``base_v3``, ...
    so an export never touches the files of an earlier one."""
    base = os.path.splitext(base)[0]
    if not existing_exports(base):
        return base
    n = 2
    while existing_exports(f"{base}_v{n}"):
        n += 1
    return f"{base}_v{n}"


def planned_files(sheets, base: str, settings, cut_files=True, assembled=False, sheet_models=False) -> list[str]:
    """The files an export to ``base`` writes (see ``export_all`` and ``export3d.export_step``)."""
    base = os.path.splitext(base)[0]
    nums = sheet_numbers(sheets)
    out = []
    if cut_files:
        for sh in sheets:
            ms = settings.machine(getattr(sh, "process", "laser")) if hasattr(settings, "machine") else settings
            n, total = nums[sh.index]
            stem = sheet_file_stem(sh, n, total, base, settings)
            out += [f"{stem}.{f}" for f in (CUT_EXTS if ms.output_format == "both" else [ms.output_format])]
    if assembled:
        out.append(assembled_path(base))
    if sheet_models:
        for sh in sheets:
            n, total = nums[sh.index]
            out.append(sheet_file_stem(sh, n, total, base, settings) + ".step")
    return out


def replaced_files(sheets, base: str, settings, cut_files=True, assembled=False, sheet_models=False):
    """What an export to ``base`` does to files that are already there:
    (files it overwrites, old sheet files it deletes)."""
    base = os.path.splitext(base)[0]
    plan = planned_files(sheets, base, settings, cut_files, assembled, sheet_models)
    overwritten = [p for p in plan if os.path.exists(p)]
    exts = (CUT_EXTS if cut_files else ()) + (("step",) if sheet_models else ())
    deleted = [p for p in _old_exports(base, exts) if p not in plan] if exts else []
    return overwritten, deleted


# ---------------------------------------------------------------------------

def _info_height(sh):
    return max(4.0, min(sh.width, 600) / 75)


def write_dxf(sheets: list[Sheet], path: str, settings, gap: float = 20.0, infos=None):
    import ezdxf
    from ezdxf import colors as dxfcolors
    from ezdxf import units

    doc = ezdxf.new("R2010", setup=True)
    doc.units = units.MM
    doc.header["$MEASUREMENT"] = 1
    msp = doc.modelspace()
    layers = {}

    def layer(name, hexcolor):
        if name not in layers:
            rgb = _rgb(hexcolor)
            ly = doc.layers.add(name, color=_nearest_aci(rgb, dxfcolors))
            ly.rgb = rgb
            layers[name] = {"layer": name, "color": ly.color, "true_color": dxfcolors.rgb2int(rgb)}
        return dict(layers[name])

    ox = 0.0
    for sh in sheets:
        if getattr(settings, "draw_sheet_outline", False):
            msp.add_lwpolyline([(ox, 0), (ox + sh.width, 0), (ox + sh.width, sh.height), (ox, sh.height)],
                               close=True, dxfattribs=layer("SHEET", _color(settings, "outline_color")))
        for name, col, loops in _cut_layers(sh, settings):
            layer(name, col)        # cut layers always exist, so CAM templates find them
            for lp in loops:
                c = _is_circle(lp)
                if c:
                    msp.add_circle((c[0] + ox, c[1]), c[2], dxfattribs=layer(name, col))
                    continue
                msp.add_lwpolyline([(x + ox, y, 0, 0, b) for x, y, b in lp], format="xyseb", close=True,
                                   dxfattribs=layer(name, col))
        for name, loops in _pocket_layers(sh):
            col = _color(settings, "pocket_color")
            for lp in loops:
                c = _is_circle(lp)
                if c:
                    msp.add_circle((c[0] + ox, c[1]), c[2], dxfattribs=layer(name, col))
                    continue
                msp.add_lwpolyline([(x + ox, y, 0, 0, b) for x, y, b in lp], format="xyseb", close=True,
                                   dxfattribs=layer(name, col))
        drill = _drill(sh, settings)
        if drill:
            r, centres = drill
            attrs = layer("DRILL", _color(settings, "drill_color"))
            for x, y in centres:
                msp.add_circle((x + ox, y), r, dxfattribs=dict(attrs))
        for pl in sh.parts:
            for poly in _label_polys(pl, settings):
                msp.add_lwpolyline([(x + ox, y) for x, y in poly], close=True,
                                   dxfattribs=layer("ENGRAVE", _color(settings, "engrave_color")))
        if infos and sh.index in infos:
            h = _info_height(sh)
            msp.add_text(infos[sh.index], height=h,
                         dxfattribs=layer("INFO", _color(settings, "info_color"))).set_placement((ox, sh.height + h))
        ox += sh.width + gap
    doc.saveas(path)


def _nearest_aci(rgb, dxfcolors):
    best, best_d = 7, float("inf")
    for aci in range(1, 256):
        r, g, b = dxfcolors.aci2rgb(aci)
        d = (r - rgb[0]) ** 2 + (g - rgb[1]) ** 2 + (b - rgb[2]) ** 2
        if d < best_d:
            best, best_d = aci, d
    return best


# ---------------------------------------------------------------------------

def _f(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _svg_loop(lp, H, ox=0.0):
    """SVG path data; y is flipped (SVG is y-down)."""
    m = len(lp)
    x0, y0, _ = lp[0]
    d = [f"M{_f(x0 + ox)},{_f(H - y0)}"]
    for k in range(m):
        x, y, b = lp[k]
        nx, ny, _ = lp[(k + 1) % m]
        if abs(b) < 1e-12:
            if k < m - 1:
                d.append(f"L{_f(nx + ox)},{_f(H - ny)}")
            continue
        theta = 4 * math.atan(b)
        c = math.hypot(nx - x, ny - y)
        if c < 1e-12:
            continue
        r = c / (2 * math.sin(abs(theta) / 2))
        large = 1 if abs(theta) > math.pi else 0
        # flipping y and SVG's y-down screen cancel out: a CCW arc still looks CCW,
        # and SVG's sweep-flag 1 means clockwise on screen
        sweep = 0 if theta > 0 else 1
        d.append(f"A{_f(r)},{_f(r)} 0 {large} {sweep} {_f(nx + ox)},{_f(H - ny)}")
    d.append("Z")
    return "".join(d)


def sheet_svg(sheets: list[Sheet], settings, gap: float = 20.0, infos=None) -> str:
    total_w = sum(s.width for s in sheets) + gap * max(0, len(sheets) - 1)
    H0 = max((s.height for s in sheets), default=0)
    pad = max((_info_height(s) * 2 for s in sheets if infos and s.index in infos), default=0)
    H = H0 + pad          # y of the bottom edge in SVG coordinates; info text sits in the pad on top
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_f(total_w)}mm" height="{_f(H)}mm" '
        f'viewBox="0 0 {_f(total_w)} {_f(H)}">',
        "<!-- generated by VectorJoint; units: mm -->",
    ]
    ox = 0.0
    for sh in sheets:
        out.append(f'<g id="sheet{sh.index + 1}" data-thickness="{sh.thickness:g}" '
                   f'data-machine="{getattr(sh, "process", "laser")}">')
        if getattr(settings, "draw_sheet_outline", False):
            out.append(f'<g id="SHEET"><rect x="{_f(ox)}" y="{_f(H - sh.height)}" width="{_f(sh.width)}" '
                       f'height="{_f(sh.height)}" fill="none" stroke="{_color(settings, "outline_color")}" '
                       f'stroke-width="0.1"/></g>')
        for name, col, loops in _cut_layers(sh, settings):
            if not loops:
                continue
            out.append(f'<g id="{name}" fill="none" stroke="{col}" stroke-width="0.1">')
            out.extend(f'<path d="{_svg_loop(lp, H, ox)}"/>' for lp in loops)
            out.append("</g>")
        for name, loops in _pocket_layers(sh):
            out.append(f'<g id="{name}" fill="none" stroke="{_color(settings, "pocket_color")}" stroke-width="0.1">')
            out.extend(f'<path d="{_svg_loop(lp, H, ox)}"/>' for lp in loops)
            out.append("</g>")
        drill = _drill(sh, settings)
        if drill and drill[1]:
            r, centres = drill
            out.append(f'<g id="DRILL" fill="none" stroke="{_color(settings, "drill_color")}" stroke-width="0.1">')
            out.extend(f'<circle cx="{_f(x + ox)}" cy="{_f(H - y)}" r="{_f(r)}"/>' for x, y in centres)
            out.append("</g>")
        eng = []
        for pl in sh.parts:
            polys = _label_polys(pl, settings)
            if polys:
                d = "".join("M" + "L".join(f"{_f(x + ox)},{_f(H - y)}" for x, y in p) + "Z" for p in polys)
                eng.append(f'<path d="{d}"><title>{_esc(pl.part.name)}</title></path>')
        if eng:
            out.append(f'<g id="ENGRAVE" fill="none" stroke="{_color(settings, "engrave_color")}" '
                       f'stroke-width="0.1">')
            out.extend(eng)
            out.append("</g>")
        if infos and sh.index in infos:
            h = _info_height(sh)
            out.append(f'<g id="INFO"><text x="{_f(ox)}" y="{_f(H - sh.height - h)}" font-family="Helvetica, Arial" '
                       f'font-size="{_f(h)}" fill="{_color(settings, "info_color")}">{_esc(infos[sh.index])}'
                       f'</text></g>')
        out.append("</g>")
        ox += sh.width + gap
    out.append("</svg>")
    return "\n".join(out)


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def write_svg(sheets, path, settings, infos=None):
    with open(path, "w", encoding="utf-8") as f:
        f.write(sheet_svg(sheets, settings, infos=infos))


# ---------------------------------------------------------------------------

def remove_old_files(paths):
    """Delete an earlier export's sheet files. A file that can't be deleted (on Windows: open
    in another program) stops the export with an error, rather than leaving a sheet behind
    that no longer exists and could be cut by mistake."""
    stuck = []
    for old in paths:
        try:
            os.remove(old)
        except FileNotFoundError:
            pass
        except OSError:
            stuck.append(os.path.basename(old))
    if stuck:
        raise IOError("These sheet files of the last export couldn't be deleted, so nothing new "
                      "was written: " + ", ".join(stuck) + ". If another program has them open, "
                      "close them there and export again.")


def export_all(sheets: list[Sheet], base_path: str, settings) -> list[str]:
    """Write one file per sheet (per format); returns the paths written.

    Names say what is on the sheet, see ``sheet_file_stem``. Files from an
    earlier export to the same base that follow this exact pattern are
    removed first, so a sheet that no longer exists can't be cut by mistake.
    (Only SVG and DXF files: the STEP files of ``export3d`` are left alone.)"""
    base, _ = os.path.splitext(base_path)
    if os.path.dirname(base):
        os.makedirs(os.path.dirname(base), exist_ok=True)
    remove_old_files(_old_exports(base, CUT_EXTS))
    nums = sheet_numbers(sheets)
    written = []
    for sh in sheets:
        proc = getattr(sh, "process", "laser")
        ms = settings.machine(proc) if hasattr(settings, "machine") else settings
        n, total = nums[sh.index]
        stem = sheet_file_stem(sh, n, total, base, settings)
        infos = {sh.index: sheet_caption(sh, n, total)} if getattr(ms, "sheet_info", False) else None
        fmts = ["svg", "dxf"] if ms.output_format == "both" else [ms.output_format]
        for fmt in fmts:
            p = f"{stem}.{fmt}"
            try:
                (write_svg if fmt == "svg" else write_dxf)([sh], p, ms, infos=infos)
            except PermissionError as e:
                raise IOError(f"Couldn't write {os.path.basename(p)} ({e.strerror}). If another "
                              "program has it open, close it there and export again.") from e
            written.append(p)
    return written
