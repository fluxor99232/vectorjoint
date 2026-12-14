# Developer guide

Everything a new developer needs to continue Tabsmith: why it exists, how it
works, what has been verified, and what is still open. The user-facing
documentation is the [README](../README.md).

## 1. Background and goals

Tabsmith turns a 3D design made of flat plates (boxes, cabinets, shelves,
trays with dividers) into finger-jointed, laser-cuttable parts laid out flat.

The workflow it was built for:

1. Design in **Shapr3D** on a Mac, as plain plates without joints.
2. Export **STEP**.
3. Tabsmith finds the plates, adds the joints, flattens and nests the parts, and
   writes **SVG/DXF**.
4. Cut in **LightBurn**.

The first user's setup, which the defaults reflect:

| | |
|---|---|
| Material | Mostly 3 mm sheet. Kerf 0.1 mm at 3 mm, stored per material in LightBurn |
| Laser bed | 750 × 460 mm (default sheet size) |
| Software | Shapr3D, LightBurn, macOS on Apple Silicon. Windows and Linux machines exist too |
| Kerf | Compensated **in LightBurn** (default). Tabsmith exports true-size parts |

Requirements from the user, in their words where useful:

* "A proper Mac app": open STEP, add finger joints, output DXF or SVG with all
  parts laid out flat, with a preview and relevant options.
* "Handles cross-halving joints and three-way joints etc. well."
* Both modelling styles must work: plates that **overlap** at the corners, and
  plates that **stop at each other's faces** ("no overlap", Shapr3D's natural
  style). The user offered to restrict Tabsmith to one style. We kept both,
  because both produce the same result.

## 2. Status

### Where to pick up (state of 14 December 2026)

Recent work, newest first. Everything here is covered by tests and was
tried in the app by the user ("works fine"), but **none of it has been cut
on a real machine** yet:

| Feature | Code | Tests | Notes |
|---|---|---|---|
| Dovetail keys on edge-to-edge seams (puzzle-piece joints between coplanar parts of one thickness): one-sided by default, optional alternating, depth/width settings, margins of a key's depth | `dovetail.py`, `joints._dovetail_joints` (§5.1 step 8) | `test_dovetail.py` | Only seams that are modelled; large panels are not yet split automatically to fit a sheet (see §11) |
| STEP export, assembled and laid out on sheets | `export3d.py` | `test_export3d.py` | |
| Example designs (File ▸ Open Example) | `examples.py`, `examples/*.step` | `test_examples.py` | Add a model to `tests/models.py`, write its STEP, add an `Example` |
| Split joints, *Shared slots* style | `joints._split_count`, `_apply_splits` | `test_split.py` | |
| Hidden dados for T-joints (CNC) | `joints.py` (dado), `pockets.py` | `test_dado.py` | |
| Pockets, screw holes, corner reliefs (CNC) | `pockets.py`, `screws.py`, `relief.py` | §8a–8c | |
| Laser/CNC machines, materials, project files | `settings.py`, `project.py`, `app/` | `test_machines.py`, `test_project.py` | |

Open threads:

* **Physical fit.** Finger clearance, dovetail key fit and dado fit have not
  been tuned against real cuts (§11, item 2). Expect the first feedback to be
  about tightness.
* The developer branch history is `claude/project-files`; whether it has been
  merged into `main` is visible on GitHub. Start new work from `main` once it is.
* Next ideas, ordered, are in §11.

### Verified

* **142 tests** pass (about 10 minutes; `QT_QPA_PLATFORM=offscreen python -m
  pytest -q tests`). In `test_joints_are_valid`, every sample model is checked for:
  * **No interference:** finished parts never overlap.
  * **Volume conservation:** nothing is lost or added.
  * **Single pieces:** each part is exactly one solid, and its flat outline has one outer loop.
* **Real Shapr3D exports** were tested in eight variants. In each, the dividers
  are flush with the walls, so there are **no overlaps**:
  * box corners with and without overlaps, flush and raised bottom
  * crossing dividers with and without overlaps, flush and raised bottom

  The user's files are **not committed**: their headers contain a username and
  temp-file paths. `tests/models.py` rebuilds the same geometry instead, as the
  `shapr_*` models.
* **macOS app, Apple Silicon:**
  * `packaging/build_mac.sh` built, signed and packaged it on the user's Mac.
  * The app opens files, and the bundled command line produces correct output.
* **Linux:** the PyInstaller bundle builds, and both its CLI and GUI run (GUI under xvfb).

### Not verified yet

* The GitHub Actions workflow (`.github/workflows/build-mac.yml`) has never run.
* The Intel Mac build has never been made.
* Windows has never been tried. The code is portable, and only the packaging script is Mac-specific.
* Cutting real parts on the laser has not been reported back. The fit
  (finger clearance, kerf) has not been tuned against physical results.

### One unresolved incident

On the user's Mac, the app once reported that STEP files on the Desktop had no
STEP header, although `xxd` showed a normal file. The problem disappeared after
moving the files between folders. The most likely cause is iCloud Desktop sync
serving files that were not yet fully downloaded.

`stepio.read_step` now reports the file's size and first bytes when this
happens, so a repeat can be diagnosed. The same work made STEP reading
locale-proof (see §6) and added support for gzip/zip/UTF-16/BOM STEP files.

## 3. Setup

```bash
python3.12 -m venv .venv          # Python 3.11–3.13 (OCP wheels)
.venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m tabsmith                     # app
.venv/bin/python -m tabsmith design.step         # CLI
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests
```

* `requirements.txt` pins the versions that are known to work:

  | Package | Version |
  |---|---|
  | cadquery-ocp | 8.0.1.1.0 (OpenCascade 8) |
  | ezdxf | 1.4.5 |
  | PySide6-Essentials | 6.12.1 |
* **Headless Linux:** Qt needs `libegl1 libgl1 libxkbcommon0 libfontconfig1`. The
  GUI also needs `xvfb` and the `libxcb-*` packages. Without them, label text
  silently comes out empty, because labels are made from Qt font outlines.
* `python -m tests.models examples` regenerates `examples/*.step` (only the
  header date changes for unchanged models: don't commit those).

## 4. Architecture

```
STEP ──stepio──▶ NamedSolid[] ──plates──▶ Plate[] ──joints──▶ Plate.jointed
                                                                     │ reliefs (CNC only)
                                                                     ▼
                                                     ┌──────── Plate.shape
                     Part2D[] ◀──flatten─────────────┘
                        │
                        └──layout──▶ Sheet[] ──export──▶ SVG / DXF
```

`pipeline.Pipeline` runs these stages and caches them by the settings each one
depends on:

* Changing a layout setting doesn't redo the 3D work.
* Changing the kerf, or which machine cuts a material, only re-flattens.
* `MACHINE_KEYS` (`laser`, `cnc`, `materials`, `cnc_above`) never touch the
  joints. Inside each machine, `FLATTEN_KEYS` (kerf) re-flatten and
  `OUTPUT_KEYS` only matter at export. `RELIEF_KEYS` (`relief`,
  `relief_corners`, `tool_diameter`) re-run only the relief stage, and only
  when some material is on the CNC. **Every other setting re-runs the joint
  stage.** `Pipeline.joint_builds` counts joint-stage runs (tests use it);
  `joint_version` changes whenever 3D shapes change (the 3D view's mesh cache).
* **Machines.** `Settings.process_for(t)` picks `"laser"` or `"cnc"` per material
  thickness: `materials[material_key(t)]` if the user chose, else
  `t > cnc_above + thickness_tolerance`. Flattening applies kerf to laser
  parts only. Layout runs once per machine with that machine's settings (CNC
  via `CncSettings.layout_view()`, which raises spacing to the tool diameter),
  tags each `Sheet.process`, and renumbers sheets across both.
* **Thresholds and defaults (app).** `cnc_above` is app-wide: the app stores it
  with the defaults (QSettings `defaults`, edited in Settings…) and sets it on
  every design it opens, so changing it re-sorts *Auto* materials everywhere.
  Sidecars and projects still record it, so the CLI reproduces the app's
  choice. Settings missing from a sidecar or project are taken from the
  user's defaults (`Settings.from_dict(d, base)`). Files from before the
  split had layout, output and kerf keys at the top level; `from_dict` reads
  them as laser settings.
* `joint_version` increments whenever joints are rebuilt. The app uses it to
  cache 3D meshes.

### Modules

| Module | What it does |
|---|---|
| `occ.py` | Thin helpers over OCP: booleans with fuzzy tolerance, boxes, prisms, bbox, point classification, frames. Silences OCCT's console output. |
| `stepio.py` | XCAF STEP reader that keeps names (see §7), with a plain-reader fallback, and decompression/re-encoding of odd files. Also `write_step` for tests. |
| `plates.py` | `analyse_solid`: a solid is a plate if its two largest parallel planar face groups are one thickness apart. `auto_name`: names unnamed plates by position. |
| `joints.py` | The joint engine (§5). |
| `flatten.py` | Sections each plate at mid-thickness into 2D loops of lines and true arcs (`(x, y, bulge)`, like DXF LWPOLYLINE), with an optional kerf offset (`BRepOffsetAPI_MakeOffset`, arc joins). |
| `layout.py` | Orients each part (minimum-area rectangle of its hull), packs parts with MaxRects (bottom-left), one sheet set per thickness. Places labels at the point of greatest clearance. |
| `text.py` | Label text as polylines from Qt font outlines (Helvetica). Creates an offscreen `QGuiApplication` when needed. |
| `export.py` | SVG and DXF writers, file names, sheet captions (§8). |
| `export3d.py` | STEP export of the finished parts: assembled, and per sheet (`on_sheet`: plate frame, flip about y, layout xform, z = 0..t), with screw holes drilled. App: worker slot `export_step`; CLI `--step`. |
| `examples.py` | File ▸ Open Example: `EXAMPLES` (STEP stem, title, settings), `install` copies one as a project to `~/Documents/Tabsmith Examples`. The STEP files are in `examples/` (bundled by the spec). |
| `dovetail.py` | Dovetail keys on edge-to-edge seams (§5, step 8): `find_seams`, `rounding`/`key_size`, `key_face` (filleted with `BRepFilletAPI_MakeFillet2d`), `place_keys`, `cut_keys`. |
| `relief.py` | CNC corner reliefs (dogbone / T-bone) and the check for areas the tool can't reach (§8a). |
| `screws.py` | CNC screw holes that hold parts to the spoilboard (§8b); their 3D positions (`screws_3d`). |
| `pockets.py` | CNC pockets: which are supported, matching after reliefs, 2D pockets and sides (§8c). |
| `settings.py` | `Settings` dataclass: shared joint settings, `laser: LaserSettings` and `cnc: CncSettings` (both `MachineSettings`), `materials` (thickness → machine), per-joint/per-part overrides, sidecar JSON. |
| `project.py` | `.tabsmith` project files: linked STEP path (relative, with an absolute fallback), `Settings`, output base. |
| `cli.py` | Command line, including `--watch`. |
| `app/` | PySide6 app: `mainwindow.py` (tables, actions, watch/auto-export, help), `preferences.py` (Settings… dialog), `theme.py` (light/dark colours, app style sheet), `viewer3d.py` (OpenGL 3.3 core viewer with painter overlay labels), `sheetview.py` (QGraphicsView of the sheets), `settingspanel.py`, `worker.py` (runs the pipeline on a QThread). |

## 5. The joint engine (`joints.py`)

This is the core of the project. The approach is **overlap-based**: every bit
of space claimed by two or more plates is a joint region, and each region is
handed to exactly one owner. The invariants in §2 follow from that.

### 5.1 Steps

1. **Extend butt joints** (`extend_butt_joints`). A face of plate A that lies
   on the top or bottom plane of plate B and points into B is prismed through
   B's thickness and fused onto A. This turns the no-overlap style into the
   overlap style. Result: `Plate.extended`.
2. **Pairwise overlaps** (`find_joints`). `common()` of every non-parallel pair
   of extended plates gives the overlap pieces.
3. **Corners.** The part of an overlap that is shared with a third plate is a
   `Corner` with exactly one owner (`_corner_owner`: priority if
   `corner_owner == "priority"`, then the larger face area, then the lower index).
   Everything else is the pair's **core**, and each core solid becomes a `Joint`.
4. **Classification** (`_analyse`):
   * The joint direction is `d = nA × nB`.
   * For each plate, probes are placed just beyond both sides of the core,
     across the joint, at 20/50/80 % of its length. If the plate has material
     on only one side, its **edge** is in the joint. If it has material on
     both sides, it is **pierced**.

   | Plate edges in the joint | Joint kind |
   |---|---|
   | Both plates | **fingers** |
   | One plate | **tabs** (tabs through slots) |
   | Neither plate | **halving** |

   Probes beyond each end of the joint line record which plate continues there
   (`open_a`/`open_b`). Inside a corner region, only the corner owner counts.
   The ends also fix `end_owner`, which constrains finger parity so that
   corner cubes never come loose.
5. **Split promotion** (`promote_splits`). Take a halving where neither
   plate's slot could open to a free edge (`_halving_options` is false both
   ways), e.g. a raised bottom passing right through a divider. It can't be
   assembled, so every crossing of that plate pair becomes **split**. The
   smaller plate (`flip` swaps this) is cut into two halves later.
6. **Segmentation** (`segment_joint`). The core is cut into slabs along `d`,
   and owners alternate:
   * **fingers:** the count comes from `finger_for(t)` (auto `max(6, 3t)`) and
     `min_fingers`. Parity is set by the corner owners at both ends.
   * **tabs:** the pierced plate owns the end segments, so slots are closed.
   * **dado** (hidden; `_wants_dado`: auto tabs with `cnc.t_joints == "dado"`
     and a CNC slot plate, or the override): `_dado_plan` sets `Joint.dado =
     (grooved, inserted, depth, side, setback)` or gives the reason it
     can't (not a T-joint, grooved plate on the laser, groove narrower than
     the tool, under `MIN_DADO_WALL` to an edge across the groove by probes,
     joint shorter than `2·setback + 2·tool`); then it falls back to tabs (a
     note only for an explicit override). Segments: setback (grooved), tongue
     (inserted), setback (grooved).
   * **halving:** two segments, slotted from opposite open ends, meeting at
     `halving_split`.
   * **split:** `Joint.split_style` from `settings.split_style` (auto) or the
     `split_shared` override (stored as kind `split`; the worker reports
     `split_shared` to the UI). *alternate*: `4k+1` segments in the pattern
     whole, half A, whole, half B, …, whole; the tabs of the two halves
     alternate through one row of slots, and the plate that stays whole keeps
     material between every slot. *shared*: `2k+1` segments (`_split_count`),
     whole, tab, whole, …; tab segments are `Segment.shared` and go to no
     half: `_apply_splits` cuts every tab at the crossed plate's mid plane
     (`_halfspace(shift=cl/4)`, a gap of half the clearance).
   * **pre-split** (`Joint.partner >= 0`): two **coplanar** plates (same plane
     and thickness) that both butt into the same plate from opposite sides.
     This is how no-overlap designs model a divider that's already cut where
     it crosses something. It gets the same patterns: alternating tabs
     between `a` and `partner`, or shared tabs, where each half loses the
     part of the tab beyond the crossed plate's mid plane (`build`). `find_joints` collects these from
     `cop_pairs` and skips their 3-plate corners.
7. **Cut** (`build`):
   * Each segment's piece of the core is removed from every member that
     doesn't own it, widened by `clearance/2` at interior boundaries.
   * Dado: `_dado_slab` is the half space beyond the groove floor. The
     grooved plate loses core ∩ slab over the tongue's length, widened by
     `clearance` across (`translate`). The inserted plate keeps only that
     (without the clearance): the tongue. Corner reliefs come later, as for
     any joint (the setback keeps a tool radius + `MIN_DADO_WALL` for a
     T-bone past the groove's end). `_dado_corners`: an inserted plate never owns a 3-way corner
     with its grooved plate. `_dado_notes`: dados in both faces.
   * Corner regions are removed from every plate except the owner.
   * One `cut_many` per plate, then `unify`.
   * `_apply_splits` then cuts each split plate along the crossing plate's mid
     plane. Each tab segment goes to its half. The halves are named
     `Name (upper)`/`(lower)`, `(front)`/`(back)` or `(left)`/`(right)`,
     and the extra halves are appended to the plate list.
8. **Dovetail keys** (`_dovetail_joints`, before the splits, with
   `settings.seam_joints == "dovetail"`): `dovetail.find_seams` sections every
   pair of coplanar plates of one thickness whose originals don't overlap at
   mid-thickness and keeps collinear straight edges shared over at least
   `MIN_SEAM`. Work is in a seam frame (x along the seam, y into `b`).
   Sizes: radius `r` = tool/2 (CNC) or `clamp(t/3, 0.5, 2)` (laser); depth
   `d = max(2.5t, 8r, 8)` (or `dovetail_depth`), head `1.4d` (or
   `dovetail_width`), neck `head/1.4`; depth and neck at least `4r + 1`
   (`key_size`). Margin (`margin_for`) `max(d, 2t, 4r, 5)`. `place_keys`: a band `d + margin` deep on each side
   of the seam, minus the plate's current shape (fingers, holes, edges
   already cut), gives blocked x intervals (± head/2 + margin); free runs are
   filled at pitch `3·head`. `dovetail_style` *one_side* (default): every
   key belongs to the plate with the larger volume (*Flip* swaps);
   *alternate*: directions take turns. `cut_keys` fuses each key
   to its owner and cuts the socket (offset by the clearance) from the other.
   Joints have `auto_kind == "dovetail"` and one segment per key (its owner).
   The pipeline's joint key adds the tool and the machine choice
   (`_seam_relevant`) only once the design has seams.

### 5.2 Joint keys and overrides

* Overrides are keyed by **names**, not indices, so they survive re-exports:
  * a joint: `"NameA | NameB"`, plus `" #k"` when one pair has several cores
  * a pre-split joint: `"Half1 + Half2 | Whole"`
  * a part: its name
* Renaming parts therefore orphans their overrides, which is harmless.

### 5.3 Naming (`plates.auto_name`, `stepio.is_generic`)

* **Generic names.** Shapr3D names every body `Body 01` and copies `Body 01 (1)`.
  These count as generic, as do `Part 3`, `root`, `Solid1`, an empty name, etc.
* **By position.** Generic plates are named from their normal axis and position:
  * horizontal: Bottom / Top / Shelf
  * normal along y: Front / Back / Divider
  * normal along x: Left / Right / Partition
* **Walls vs dividers.** A vertical plate is a wall only near the outside of
  the assembly (outer 25 %). The lowest horizontal plate in the lower half is
  the Bottom, even when it is raised.
* **Pieces.** Coplanar plates with the same role are pieces of one plate, and
  are named e.g. `Partition (front, upper)`.
* **Your own names win.** Bodies renamed in Shapr3D keep their names. Shapr3D
  stores body names on `MANIFOLD_SOLID_BREP` entities, which
  `read_step.solid_name` reads.

## 6. OpenCascade 8 / OCP quirks

* Static methods keep the `_s` suffix, but `TopoDS.Face` etc. don't. Use
  `occ._static(cls, name)`, which finds either.
* `TopTools_ListOfShape` is now `OCP.collections.List_TopoDS_Shape`, and
  `TDF_LabelSequence` is now `OCP.collections.Sequence_TDF_Label` (see the
  import fallbacks).
* `Bnd_Box.Get()` is unusable: use `CornerMin()`/`CornerMax()`.
* `gp_Trsf.SetTransformation(gp_Ax3)`, the one-argument form, maps world to
  local. `occ.frame_trsf` depends on that.
* **Locale:** Qt switches the C locale to the system one (e.g. German decimal
  commas), which can break STEP number parsing. `stepio._c_numeric()`,
  `app/main.py` and `text.py` reset `LC_NUMERIC` to `C`.
* Booleans use a fuzzy value of `1e-5`. `MIN_VOL = 1e-3` mm³ separates real
  pieces from slivers.
* OCP links against ~58 VTK libraries, so the app bundle is ~1 GB (VTK ~300 MB).
  They can't be left out: OCP won't import without them.

### Qt / PySide notes

* **Keep Python references to `QGraphicsScene` items.** `SheetView` stores every
  item it adds in `_items`. Without that, PySide deleted the item under the
  mouse once `itemAt()` had returned a wrapper for it and the wrapper was
  dropped: clicking a sheet made its background disappear.
* **Colours for text** come from `theme.py`, computed from the current palette.
  `palette(mid)` in a style sheet is nearly black in macOS dark mode. Mark
  labels with `setProperty("role", "heading" | "secondary")`. The main window
  re-applies the style sheet and redraws the sheet view when the system
  switches between light and dark.
* The toolbar can't be hidden (no context menu, no toggle action), and window
  geometry and splitter sizes are kept in QSettings, never toolbar state.

## 7. STEP specifics

* XCAF reading walks free shapes, assemblies and references, applying locations.
* **Name priority** for each solid:
  1. the solid's own entity name, if it isn't generic
  2. otherwise the instance or product name, if it isn't generic
  3. otherwise `"Part"`, with `generic=True`
* Duplicate names become `Name 1`, `Name 2`.
* `read_step` (all problems raise `IOError` with a readable message):
  1. reads the bytes in Python first
  2. unpacks gzip/zip and decodes UTF-16/BOM files
  3. tries XCAF, then the plain reader, then the same from a temp copy

## 8. Output conventions

* **Coordinates.** Internally, 2D is y-up in mm, the same as DXF. SVG flips y
  to its y-down screen coordinates.
* **SVG arcs.** Flipping y and SVG's y-down screen cancel out, so a CCW arc
  (positive bulge) uses **sweep-flag 0**. `test_arcs_bulge_the_right_way`
  guards this. It was wrong once.
* **Colours** default to LightBurn's palette layers and are configurable per
  machine (`cut_color`, `engrave_color`, `outline_color`, `info_color`, and on
  the CNC `inside_color`); `export.DEFAULT_COLORS` has the defaults:

  | Layer | Colour | LightBurn layer |
  |---|---|---|
  | `CUT` (laser) / `CUT_OUTSIDE` (CNC) | `#FF0000` | 02 |
  | `CUT_INSIDE` (CNC: holes, slots; `inside_layer`, else on `CUT`) | `#FF8000` | |
  | `DRILL` (CNC screw holes, circles) | `#FF00FF` | |
  | `ENGRAVE` (part names) | `#0000FF` | 01 |
  | `SHEET` outline (optional) | `#A0A0A0` | must be set to Output off |
  | `INFO` sheet description (optional) | `#00A000` | must be set to Output off |
* **DXF:** R2010, mm units. Layers get a true colour plus the nearest ACI
  colour for older software; entities carry both too. Cut layers always exist,
  even when empty. SVG uses `<g id="CUT">` etc. with the same names.
* **Sheet info** (`sheet_info`): `export.sheet_caption`, the same text as the
  preview caption, written above the sheet (y > sheet height) on `INFO`.
* **Kerf.** With `kerf_in = "lightburn"` (default) nothing is offset. With
  `"tabsmith"`, outlines are offset by half the kerf from
  `kerf_table` (e.g. `"3: 0.1, 6: 0.15"`), falling back to `kerf`.
* **Files:** always one per sheet, named by `export.sheet_file_stem`:
  `{stem}_{laser|cnc}_{t}mm_sheet{n}of{N}_{W}x{H}mm_{k}parts[_kerf{k}mm|_tool{d}mm]`.
  Sheets are numbered per machine and thickness (`sheet_numbers`), the same
  numbers as in the preview and the Sheets tab. `export_all` first deletes
  files matching exactly this pattern for the same stem (`_old_exports`), so a
  design that shrinks from 3 sheets to 2 leaves no stale sheet 3; older-style
  names are left alone. Settings are saved next to the design as
  `{stem}.tabsmith.json`, so re-exports from Shapr3D keep every override.
* **Machines.** `export_all` uses each sheet's machine's output settings.
* **Export destination.** Per STEP file in QSettings (`out/<step path>`), or in
  the project (`output`). Shown and changed in the panel's *Export to*.
* **Projects** (`project.py`, `*.tabsmith`) are JSON:
  `{"format": "tabsmith-project", "version": 1, "step", "step_absolute", "output", "settings"}`.
  `step` and `output` are relative to the project file. Loading tries `step`,
  then `step_absolute`, and leaves a missing STEP for the caller (the app
  offers *Locate…*). A newer `version` is refused. In the app, an open project
  replaces the sidecar: edits mark the window modified (`[*]` in the title) and
  are written by Save Project, and the sidecar is left alone. With a plain STEP
  open, the sidecar is still saved on every change. The CLI accepts a project
  in place of the STEP file; its options still override the project.

## 9. Tests

`tests/test_engine.py`, with models built in `tests/models.py`:

| Model | Covers |
|---|---|
| `butt_box`, `overlap_box`, `rotated_box` | finger boxes, both modelling styles, arbitrary orientation |
| `shelf` | tabs through slots, filleted corners (arcs) |
| `egg_crate` | cross-halvings |
| `tray` | dividers: halving + tabs + fingers together |
| `mixed_box` | 6 mm + 3 mm plates (separate sheets) |
| `recessed_shelf` | partial overlap, hole on a joint |
| `pocket_box` | 18 mm box with pockets: grip recess deeper than half the thickness, square pocket, both sides of a plate, one open to an edge |
| `cabinet` | the shelf in 18 mm (CNC; the hidden-dado example) |
| `two_piece_box` | open box whose bottom is two coplanar halves (dovetail seam between finger joints) |
| `table_top` | three 18 mm boards edge to edge, a hole on one seam (dovetails, CNC) |
| `shapr_*` | geometry of the user's real Shapr3D exports (box corners, dividers; overlap / no-overlap; flush / raised bottom) |

`EXPECTED` pins the plate count, joint count and joint kinds for each model.
Other tests cover:

* overrides
* kerf growth and kerf per thickness
* export files
* sheet limits and mixed thicknesses
* arc direction
* naming, generic-name detection
* split and pre-split joints (including *Flip*)
* STEP file variants

`tests/test_dado.py` hidden dados; `tests/test_split.py` the split styles;
`tests/test_examples.py` the examples menu; `tests/test_export3d.py` the STEP export;
`tests/test_dovetail.py` dovetail keys (models `two_piece_box`, `table_top`).
`tests/test_machines.py` covers laser/CNC: threshold and per-material choice, kerf only on
the laser, older files, per-machine sheets and spacing, file names, cache keys, CLI.
`tests/test_app.py` drives the app offscreen: Materials tab, Settings…, Export to.
`tests/test_export.py` covers file names, stale-file cleanup, layers and colours;
`tests/test_relief.py` the corner reliefs and reach check.
`tests/test_project.py` covers project files: round trip, relative paths when
the folder moves, the absolute fallback, bad files, the CLI, and the app's
save/open/unsaved-changes flow (offscreen, dialogs patched). `tests/conftest.py`
creates one `QApplication` for the run, because `text.py` would otherwise
create a bare `QGuiApplication` that widgets can't use.

**Adding a case from a real file:**
1. Measure its bodies (print `bbox` per solid).
2. Rebuild them with `box(...)` in `models.py`, using the same names Shapr3D
   uses (`Body 01`, `Body 01 (1)`).
3. Add the expected counts to `EXPECTED`.

Don't commit user exports.

## 10. Packaging

* **Local build:** `packaging/build_mac.sh` does everything:
  1. installs `uv` if missing; uv fetches Python 3.12
  2. creates a venv in `build/venv` and installs the requirements plus pyinstaller and pytest
  3. builds the icon (`make_icon.py` → `iconutil`)
  4. runs the tests
  5. runs PyInstaller (`Tabsmith.spec`)
  6. signs and makes the DMG

  It ends with `dist/Tabsmith.app` and `dist/Tabsmith.dmg`.
* **Signing.** Signing is ad hoc (`TABSMITH_SIGN_ID` can set a real identity).
  It happens on a clean `ditto --noextattr` copy in a temp folder, because
  Finder/iCloud metadata on the Desktop makes `codesign` fail with *"resource
  fork, Finder information, or similar detritus not allowed"*.
* **Harmless output:**
  * PyInstaller's own signing warning
  * `Failed to collect submodules for 'OCP.TopoDS.TopoDS'`
* **Bundle layout.** `Tabsmith.app/Contents/MacOS/Tabsmith cli …` runs the
  command line (`packaging/tabsmith_app.py`). `Info.plist` registers `.step` /
  `.stp` for **Open With**.
* **CI:** `.github/workflows/build-mac.yml` builds DMGs for Apple Silicon and
  Intel. It runs when a `v*` tag is pushed or when started by hand in the
  Actions tab, and uploads the DMGs as artifacts. Untested (see §2).
* **Distribution.** Giving the app to other people needs a Developer ID
  signature and notarization (not set up).

## 8a. CNC corner reliefs (`relief.py`)

* **Where.** The relief stage runs after the joints, for plates whose material
  is on the CNC, starting from `Plate.jointed` each time. Corners are found in
  the plate's mid-thickness section, where loops are oriented with material on
  the left: an inside corner is a right turn of more than `MIN_TURN` (15°).
  Tangents at arcs are used for corners next to arcs; arcs get no relief.
* **Which.** `relief_corners = "joints"` (default) keeps corners within
  `0.3 mm + clearance` of a joint or 3-way corner region (`_point_near`, bbox
  first, then an exact distance). `"all"` takes every inside corner.
* **Shape.** Dogbone: circle of the tool radius centred one radius into the
  air along the corner's bisector, so it passes through the corner. T-bone:
  centred one radius along the normal of the *longer* edge, so the longer wall
  stays straight.
* **Narrow slots.** A straight edge between two inside corners that is shorter
  than the tool (1 % tolerance, so a slot exactly as wide as the tool still
  counts) means the tool can't enter at all: no relief there, a note in the
  Issues tab.
* **Cutting.** Plain plates (section area × thickness equals the volume) are
  cut in 2D and re-extruded, about 5× faster than a 3D boolean; others get
  through-cylinders in 3D. Each circle is a separate boolean tool: overlapping
  circles inside one compound confused OCC. Slivers under 0.5 % of the volume
  are dropped; if the reliefs would split the part, they are left out with a
  note. `flatten.section_faces` caches per shape (`Plate.sections`), and the
  2D path seeds that cache.
* **Reach check.** At flatten, `unreachable` does a morphological closing of the
  section with positive offsets only (robust in OCC): grow the part by r; the
  rest of a box is where the tool's centre can go; grow that by r; whatever
  air is left (larger than `0.25 r²`) the tool never touches. r is taken 1 %
  small so a slot exactly as wide as the tool passes. Those
  areas go to `Part2D.uncut` (hatched in the Sheets preview) and, up to five
  per part, into the Issues tab via `describe_unreachable`, which names the
  joint and the largest tool that would fit.
* **Tests:** `tests/test_relief.py`, including the 3 mm slot / 6 mm tool case.

## 8b. CNC screw holes (`screws.py`)

* Placed after layout, on each placed part's loops in sheet coordinates (so
  rotation needs no extra handling), in the layout stage: the screw settings
  are layout settings, so changing them never redoes joints, reliefs or
  flattening. Result: `Placed.screws` (centres); warnings go to
  `layout_warnings`.
* Pure numpy, no OCC: a grid (at most `MAX_GRID_POINTS`, step ≤ a third of
  the clearance) over the part; even-odd inside test and distance to the
  polylined loops. Candidates keep `margin + d/2` (+0.05) from every profile.
* The first two holes are the farthest-apart candidates (exact among the 1500
  candidates farthest from the centre), then pushed apart on a fine local grid
  (`_push`) so they sit tight in the corners. This is what the user does by
  hand: diagonally opposite corners resist the part turning best.
* More holes, one at a time at the worst-covered point, while some material
  point is more than `screw_reach` farther from every hole than from the
  nearest candidate (thin areas that can't hold a hole don't force more
  holes). Only the extra holes are spread with Lloyd's algorithm (each to the
  candidate nearest the centroid of its Voronoi cell of material points); the
  corner pair stays. Holes stay `d + margin` apart.
* **Preview colours.** The Sheets preview draws every layer in its configured
  colour (`export.layer_color`): cut / CUT_OUTSIDE, CUT_INSIDE (when
  `inside_layer`), ENGRAVE, SHEET outline (when on), INFO caption (when on),
  DRILL. Unreachable areas are hatched so they don't look like a layer.
* Export: `DRILL` layer, CIRCLE entities (DXF) or `<circle>` (SVG), only on
  CNC sheets with `screws` on.
* Tests: `tests/test_screws.py`.

## 8c. Pockets (`flatten.py`, `pockets.py`)

* **Recognition.** In the plate frame (z = 0 at mid thickness) every planar face
  with normal ±z strictly between the faces is a pocket floor
  (`flatten.Floor`: side `top`/`bottom` by the floor's normal, depth from that
  face, face moved to z = 0). Cached with the section per shape.
* **Through profile.** With floors present, `section_faces` is the union of one
  section per slab between consecutive floor levels (and the two faces): the
  plate's footprint. So a pocket never shows up as a hole however deep it is,
  and pockets on opposite faces that overlap keep the material between them
  (sections only near the two faces made that a hole once: a user's box).
  Where opposite pockets together go through, there's no material in any
  slab and it is a hole. Without floors it's the mid section
  as before. `analyse_solid` no longer warns "not a simple plate" when the
  difference is explained by floors.
* **Supported** (`check_floors`, in the relief stage, on the jointed shape):
  the floor's loops keep `EDGE_TOL` from the through profile, and the floor
  doesn't touch a joint or corner region; floors touching a dado region
  (`dados=`) are accepted as they are. Others are dropped with a note:
  the through profile already treats them as solid. Laser plates drop all.
  Result: `Plate.pockets`.
* **Reliefs.** `add_reliefs(pockets=...)` plans reliefs on each floor's loops,
  reversed (the pocket is the air), following `relief_corners` (only with
  "all": the user expects "joint corners" to leave plain pockets alone).
  Dado grooves are at joints, so they get reliefs with "joint corners" too.
  Corners on the through outline get none. They are
  cuts them as cylinders from the floor to 1 mm past the open face
  (`_cut_3d` takes `(x, y, z0, z1)`). Pocketed plates aren't prisms, so they
  take the 3D path. Afterwards `pockets.match` finds the (now larger) floors
  again on the relieved shape.
* **Reach.** `relief.unreachable_in(floor, tool, profile)` runs the closing on
  the through profile minus the floor (so a groove or rabbet that runs out of
  the edge is reachable from outside), keeping only results inside the floor; results go to `Part2D.uncut`.
* **2D and sides.** `flatten(plate, kerf, floors)` builds `Part2D.pockets`
  (`pockets.Pocket`: side A/B, depth, loops) with `pockets_2d`: pockets only on
  the bottom face → the part is mirrored (`Part2D.flipped`) and they become A.
  `_check_reach` mirrors `uncut` the same way.
* **Layout** stores the part→sheet transform in `Placed.xform` (`layout.compose`,
  `apply`, `unapply`) and moves pockets with it. Screw holes keep clear of
  pockets (`keep_out`). `screws.screws_3d` maps screw holes back through
  `xform`, the flip and the plate frame for the 3D view
  (`Viewer3D.set_markers`, cylinders from `mesh.cylinders`).
* **Export:** layers `POCKET_{A|B}_{depth}mm`, `pocket_color`; SVG groups with the
  same ids.
* **Tests:** `tests/test_pockets.py`; `pocket_box` is also in
  `test_joints_are_valid` (which now checks `Plate.jointed`: reliefs only remove
  material, and `volume(shape) <= volume(jointed)` is checked too).

## 11. Ideas and open items

Ordered by likely value to the user:

1. **More CNC.** Done: dogbone / T-bone reliefs (§8a), separate inside/outside
   cut layers, screw holes to hold parts down, pockets clear of edges and
   joints (§8c). Hidden dados for T-joints (`tests/test_dado.py`).
   Next: through dados as an option (slide-in assembly), rabbets at L corners,
   modelled rabbets and blind slots, rounded tab corners (fillets on the tab instead of
   reliefs in the slot).
   Dovetails: split a part that's too big for the sheet into pieces joined
   by dovetail keys (today only modelled seams get them); a per-seam depth.
2. **Real-world fit tuning.** After the first cuts:
   * check `clearance` and kerf against real parts
   * consider a test-fit generator: a small coupon with several clearances
3. **Actual material thickness.** Plywood sold as 3 mm is often 2.8–3.2 mm.
   Option: design at nominal thickness, cut slots for the measured one
   (per-thickness map, like `kerf_table`).
4. **True-shape nesting.** Parts are currently packed as rectangles.
5. **Joint editing in the 3D view.** E.g. clicking a joint to flip it. Today
   this is done in the Joints table.
6. **Non-90° joints** only get a warning. The laser cuts square edges.
7. **Distribution signing.** Developer ID + notarization (§10).
8. **Windows/Linux packaging.** The PyInstaller spec mostly works. Only
   `build_mac.sh` and the `BUNDLE` step are Mac-only.

## 12. Conventions

* The engine (everything outside `app/`) has no Qt dependency, except `text.py`
  for label outlines.
* Every geometry change must keep `test_joints_are_valid` green for all
  models. It checks the invariants in §2.
* Keep user-visible wording plain: the app's audience are makers, not CAD engineers.
