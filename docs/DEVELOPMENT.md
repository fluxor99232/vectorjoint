# Developer guide

Everything a new developer needs to continue VectorJoint: why it exists, how it
works, what has been verified, and what is still open. The user-facing
documentation is the [README](../README.md).

## 1. Background and goals

VectorJoint turns a 3D design made of flat plates (boxes, cabinets, shelves,
trays with dividers) into jointed parts laid out flat on sheets, for a laser
cutter or a CNC router. It doesn't depend on any particular CAD, laser or CAM
software, and it runs on macOS, Windows and Linux.

The workflow:

1. Design in any CAD program, as plain plates without joints.
2. Export **STEP**.
3. VectorJoint finds the plates, adds the joints, flattens and nests the parts, and
   writes **SVG/DXF** (and STEP of the finished parts).
4. Cut them with the software that drives the laser or the CNC router.

The defaults:

| | |
|---|---|
| Laser | 750 × 460 mm sheets. Kerf 0.1 mm at 3 mm, compensated by the laser software (VectorJoint exports true-size parts unless *Kerf compensation* is on) |
| CNC | 2500 × 1250 mm sheets, 6 mm tool, dogbone reliefs at joint corners |
| Which machine | Materials up to 6 mm on the laser, thicker ones on the CNC |

Requirements from the user, in their words where useful:

* "A proper app": open STEP, add finger joints, output DXF or SVG with all
  parts laid out flat, with a preview and relevant options.
* "Handles cross-halving joints and three-way joints etc. well."
* Both modelling styles must work: plates that **overlap** at the corners, and
  plates that **stop at each other's faces** ("no overlap", the natural way in
  most CAD programs). The user offered to restrict VectorJoint to one style. We kept both,
  because both produce the same result.

## 2. Status

### Where to pick up (state of 14 December 2026)

Recent work, newest first. Everything here is covered by tests and was
tried in the app by the user ("works fine"), but **none of it has been cut
on a real machine** yet:

| Feature | Code | Tests | Notes |
|---|---|---|---|
| Angled joints (parts meeting at e.g. 45°): fingers, tabs, splits (both styles), halvings, cut square to each part; *Angled fingers* full / flush; corners to the square part | `joints._angled_cuts`, `reach`, `_sweep`, `_corner_owner` (§5.2a) | `test_angled.py` | Kept simple, as asked: at most one angled pair per 3-way corner; no hidden dados at an angle |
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

* **201 tests** pass (about 15 minutes; `QT_QPA_PLATFORM=offscreen python -m
  pytest -q tests`). In `test_joints_are_valid`, every sample model is checked for:
  * **No interference:** finished parts never overlap.
  * **Volume conservation:** nothing is lost or added.
  * **Single pieces:** each part is exactly one solid, and its flat outline has one outer loop.
* **Real exports from a CAD program** were tested in eight variants. In each, the dividers
  are flush with the walls, so there are **no overlaps**:
  * box corners with and without overlaps, flush and raised bottom
  * crossing dividers with and without overlaps, flush and raised bottom

  The user's files are **not committed**: their headers contain a username and
  temp-file paths. `tests/models.py` rebuilds the same geometry instead, as the
  `corner_*` and `dividers_*` models.
* **macOS app, Apple Silicon:**
  * `packaging/build_mac.sh` built, signed and packaged it on the user's Mac.
  * The app opens files, and the bundled command line produces correct output.
* **Linux, x86_64:** `packaging/build_linux.sh` builds the AppImage; its command
  line exports, and the app opens a model and draws the 3D view (under Xvfb with
  Mesa).
* **Windows:** see §14.

### Not verified yet

* The Intel Mac build and the Linux ARM build have only been made by
  `.github/workflows/build.yml`, never started by a person.
* Windows: nobody has used the app on a Windows PC yet (§14).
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
.venv/bin/python -m vectorjoint                     # app
.venv/bin/python -m vectorjoint design.step         # CLI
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
* `MACHINE_KEYS` (`laser`, `cnc`, `materials`, `cnc_above`) and `EXPORT_KEYS`
  (what Run Export writes, `replace_files`) never touch the joints. Inside each machine, `FLATTEN_KEYS` (kerf) re-flatten and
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
| `examples.py` | File ▸ Open Example: `EXAMPLES` (STEP stem, title, settings), `install` copies one as a project to `VectorJoint Examples` in the Documents folder. The STEP files are in `examples/` (bundled by the spec). |
| `dovetail.py` | Dovetail keys on edge-to-edge seams (§5, step 8): `find_seams`, `rounding`/`key_size`, `key_face` (filleted with `BRepFilletAPI_MakeFillet2d`), `place_keys`, `cut_keys`. |
| Dovetail keys on edge-to-edge seams (§5, step 8): `find_seams`, `rounding`/`key_size`, `key_face` (filleted with `BRepFilletAPI_MakeFillet2d`), `place_keys`, `cut_keys`. |
| `relief.py` | CNC corner reliefs (dogbone / T-bone) and the check for areas the tool can't reach (§8a). |
| `screws.py` | CNC screw holes that hold parts to the spoilboard (§8b); their 3D positions (`screws_3d`). |
| `pockets.py` | CNC pockets: which are supported, matching after reliefs, 2D pockets and sides (§8c). |
| `settings.py` | `Settings` dataclass: shared joint settings, `laser: LaserSettings` and `cnc: CncSettings` (both `MachineSettings`), `materials` (thickness → machine), per-joint/per-part overrides, sidecar JSON. |
| `project.py` | `.vectorjoint` project files: linked STEP path (relative, with an absolute fallback), `Settings`, output base. |
| `cli.py` | Command line, including `--watch`. |
| `issues.py` | Sorts pipeline messages into error, warning or note by their wording (`level`, `counts`), for the Issues tab. A new message that is only for information needs its phrase in `_NOTES`; unknown messages count as warnings. |
| `app/` | PySide6 app: `mainwindow.py` (tables, actions, open project / load model, watch, Run Export and Auto-Export with the replace confirmations, help), `exportdialog.py` (Export As…: destination, what to export, formats, replace), centre: `view_tabs` (a document-mode tab widget with empty pages, so it looks like the side panels) above the `views` splitter with the 3D page and the sheets; `show_view` / `set_split`, `preferences.py` (Settings… dialog: the defaults, in a `SettingsPanel`), `theme.py` (light/dark colours, app style sheet), `viewer3d.py` (OpenGL 3.3 core viewer with painter overlay labels), `sheetview.py` (QGraphicsView of the sheets), `settingspanel.py` (General/Laser/CNC tabs of folding `Section`s; the fold state is kept in QSettings `panel/…`; `cnc_above` sits in General ▸ Reading the model but is stored in the app defaults, not the design), `worker.py` (runs the pipeline on a QThread), `system.py` (what differs between macOS, Windows and Linux, §14), `main.py` (start-up: OpenGL format, Windows taskbar and software OpenGL, opening files given on the command line or by the system). |

## 5. The joint engine (`joints.py`)

This is the core of the project. The approach is **overlap-based**: every bit
of space claimed by two or more plates is a joint region, and each region is
handed to exactly one owner. The invariants in §2 follow from that.

### 5.1 Steps

1. **Extend butt joints** (`extend_butt_joints`). A face of plate A that lies
   on the top or bottom plane of plate B and points into B is prismed through
   B's thickness and fused onto A. This turns the no-overlap style into the
   overlap style. An end face of A at an angle of up to
   `EDGE_CONTACT_MAX_ANGLE` (45°) to B's face that touches it along one edge
   (a square-cut part tilted a little, standing on B) is prismed along A's
   plane through B and clipped to B plus the wedge between them
   (`_edge_contact`): a bevelled butt joint. Not where A passes through the
   middle of a third plate (its tabs there hold it; extending would notch that
   plate). Result: `Plate.extended`.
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
     can't. `_dado_ends` measures the setback from where the joint ends across
     the *whole* groove (a slanted joint end, like a leaning divider running out
     past a wall's top edge, ends sooner on one side) and then moves each end in
     until the end plus the tool radius and `MIN_DADO_WALL` lies inside the
     grooved plate and clear of every other plate; `jt.dado` carries the tongue's
     `t0, t1`. Reasons it can't (not a T-joint, grooved plate on the laser, groove narrower than
     the tool, under `MIN_DADO_WALL` to an edge across the groove by probes,
     joint shorter than `2·setback + 2·tool`); then it falls back to tabs (a
     note only for an explicit override). Segments: setback (grooved), tongue
     (inserted), setback (grooved).
   * **halving:** two segments, slotted from opposite open ends, meeting at
     `halving_split`.
   * **split:** `Joint.split_style` from `settings.split_style` (auto) or the
     `split_shared` override. `settings.split_style == "auto"` (default):
     alternating when each half would get `MIN_ALTERNATING_TABS` (2) tabs
     (`_alternating_tabs`: 9+ segments), else shared (stored as kind `split`; the worker reports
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

### 5.2a Angled joints

Plates that aren't perpendicular (`perpendicular`, |nA·nB| < 1e-3) are
segmented exactly like square ones (same kinds, counts, parity, splits), but
`build` hands each such joint to `_angled_cuts`, because laser and CNC only cut
square to the sheet:

* **`reach(P, Q, d, hint)`**: in P's plane, square to the joint line, `u` points
  from P's body towards Q. Where Q's faces cross P's faces (`_crossings`, in
  closed form) gives P's shoulder `lo` (min of the near crossings: a square
  shoulder further in would dig into Q), `flush` (min of the far crossings:
  nothing sticks out of Q's far face) and `full` (max: the slot is filled, a
  corner sticks out), and `mid` (Q's mid plane, for shared split tabs).
* **Owner with its edge in the joint**: loses the overlap piece and everything
  beyond the end, and gets back a box in its own plane from `lo` to the end
  (`additions`, fused after the cuts), shortened by `clearance/2` at interior
  segment boundaries. The end is `full` with `settings.angled_ends == "full"`
  (default), else `flush`; `full` falls back to `flush` when the protruding
  wedge would hit a plate outside the joint (its `extended` shape). Modelled
  halves (pre-split) always go to `full`: the other half's shoulder is there.
* **Pierced owner** (the slot plate of tabs, halvings): keeps its material; the
  others make room for the whole crossing (`_para`).
* **Every loser** loses the overlap piece itself (a butt extension is prismed
  along the *other* plate's normal, so it can stick out of the extended plate's
  own thickness) and the **sweep** (`_sweep`) of the owner's material: the part
  inside the loser's thickness, as the convex hull of its footprint, extruded
  through it. Slots therefore come out `t/sin θ + t'/tan θ` wide.
* **Splits**: Q-owned segments sweep the crossing out of P; tab segments sweep
  it out of Q. Alternating tabs are boxes from the half's shoulder to `full`
  (the other half's shoulder), stored in `split_tabs` as `(tab, what the other
  half gives up)`. `_halfspace(..., P)` divides the halves along the plane
  square to P through the line where Q's mid plane crosses P's, so shared tabs
  meet square in the middle. The half-space box is centred on Q, not on the
  origin (a model 1 m from the origin once lost a strip of its split part).
* **Corners**: `_corner_owner` gives a 3-plate corner that contains an angled
  pair to a plate square to both others (corner priority only chooses among
  those), and the angled plates lose the corner's sweep. `_analyse` then treats
  the ends of the angled joint as closed by that plate, so a raised bottom
  through a slanted board still becomes a split, not an impossible halving.
* **Square plates the joint runs into** (`_ends_in_square_plates`, in
  `_analyse`): a plate whose normal is the joint line and which reaches the
  crossing of A and B (a side wall running down to the floor next to a slanted
  front) ends the joint at its face. Inside its thickness the crossing
  (`_para`) is added to that plate, which can keep it square-cut, and A and B
  lose it (`Joint.blocked`). Without this, the fingers of the angled joint
  grew into the wall (a user's tray with a slanted divider). What A and B lose
  by their sweeps inside the plate's thickness goes to it as well, or a
  bevelled end (an edge-contact extension) left a sliver of a slit there.
* **Corner regions** are removed from angled plates raw *and* swept (a butt
  extension can stick out of the plate's thickness).
* **Square-up safety net** (`_square_up`, designs with an angled joint): at
  the end every part without pockets keeps only material that goes through
  its whole thickness. It catches bevels other joints leave behind, e.g. a
  square joint's finger ending on a slanted part's face (model
  `slant_tray_30`, found by trying 18 variants of the user's tray: sides
  butt/overlap, divider into/between the walls, 30/45/60°, bottom full
  width/between the walls, each with every joint flipped).
* **Overlap check** (`_overlaps`, every design): after the joints, any two
  non-parallel parts still sharing more than 0.05 mm³ are reported in Issues,
  so an unusual model never exports silently broken parts.
* **Dados** are refused at an angle (`_dado_plan`), falling back to tabs.
* **Invariants**: parts never overlap and every part stays a prism
  (`test_angled.test_every_part_is_cut_square`). Volume is not conserved (gaps,
  and protruding corners), so `test_joints_are_valid` skips that check for the
  `ANGLED` models.

### 5.2 Joint keys and overrides

* Overrides are keyed by **names**, not indices, so they survive re-exports:
  * a joint: `"NameA | NameB"`, plus `" #k"` when one pair has several cores
  * a pre-split joint: `"Half1 + Half2 | Whole"`
  * a part: its name
* Renaming parts therefore orphans their overrides, which is harmless.

### 5.3 Naming (`plates.auto_name`, `stepio.is_generic`)

* **Generic names.** Some CAD programs name every body `Body 01` and copies `Body 01 (1)`.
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
* **Your own names win.** Bodies named in the CAD program keep their names.
  Names are read from the assembly structure (XCAF) and, where a program stores
  them there, from the `MANIFOLD_SOLID_BREP` entities (`read_step.solid_name`).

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
* **Colours** default to plain RGB colours that laser programs commonly map to
  their first layers (red cut, blue engrave), and are configurable per
  machine (`cut_color`, `engrave_color`, `outline_color`, `info_color`, and on
  the CNC `inside_color`); `export.DEFAULT_COLORS` has the defaults:

  | Layer | Colour | |
  |---|---|---|
  | `CUT` (laser) / `CUT_OUTSIDE` (CNC) | `#FF0000` | |
  | `CUT_INSIDE` (CNC: holes, slots; `inside_layer`, else on `CUT`) | `#FF8000` | |
  | `DRILL` (CNC screw holes, circles) | `#FF00FF` | |
  | `ENGRAVE` (part names) | `#0000FF` | |
  | `SHEET` outline (optional) | `#A0A0A0` | for reference: not to be cut |
  | `INFO` sheet description (optional) | `#00A000` | for reference: not to be cut |
* **DXF:** R2010, mm units. Layers get a true colour plus the nearest ACI
  colour for older software; entities carry both too. Cut layers always exist,
  even when empty. SVG uses `<g id="CUT">` etc. with the same names.
* **Sheet info** (`sheet_info`): `export.sheet_caption`, the same text as the
  preview caption, written above the sheet (y > sheet height) on `INFO`.
* **Kerf.** With `kerf_in = "software"` (default: the laser software offsets the
  cut) nothing is offset. With
  `"vectorjoint"`, outlines are offset by half the kerf from
  `kerf_table` (e.g. `"3: 0.1, 6: 0.15"`), falling back to `kerf`.
* **Files:** always one per sheet, named by `export.sheet_file_stem`:
  `{stem}_{laser|cnc}_{t}mm_sheet{n}of{N}_{W}x{H}mm_{k}parts[_kerf{k}mm|_tool{d}mm]`.
  Sheets are numbered per machine and thickness (`sheet_numbers`), the same
  numbers as in the preview and the Sheets tab. `export_all` first deletes
  SVG/DXF files matching exactly this pattern for the same stem
  (`_old_exports(base, CUT_EXTS)`), so a design that shrinks from 3 sheets to 2
  leaves no stale sheet 3; older-style names are left alone. `export3d.export_step`
  does the same for the sheet STEP files (only when it writes them), so neither
  deletes the other's files. `planned_files` / `replaced_files` say what an
  export would write, overwrite and delete (the app's confirmation), and
  `versioned_base` finds the first free `{stem}_v{n}` (Replace Existing Files off). Settings are saved next to the design as
  `{stem}.vectorjoint.json`, so re-exports from the CAD program keep every override.
* **Machines.** `export_all` uses each sheet's machine's output settings.
* **Export destination.** Per STEP file in QSettings (`out/<step path>`), or in
  the project (`output`). Shown at the top of Run Export's menu, changed with
  its Choose Destination… or in Export As…. What Run Export and Auto-Export write (`export_cut_files`,
  `export_assembled`, `export_sheet_models`) and `replace_files` are design
  settings, set in that menu or in Export As…. Files are only overwritten or
  deleted with `replace_files` on: Run Export asks first (QSettings
  `ask_replace`), switching on Auto-Export asks once.
* **Projects** (`project.py`, `*.vectorjoint`) are JSON:
  `{"format": "vectorjoint-project", "version": 1, "step", "step_absolute", "output", "settings"}`.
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
| `slant_tray`, `slant_tray_overlap` | 45° front on a tray: angled corner fingers, butt (bevelled foot) and overlap modelling; the overlap one has 3-way corners with the angled pair |
| `slant_tray_divider`, `slant_tray_30` | a user's variant: a second slanted board as a divider, side walls and back to the floor (mixed modelling): angled joints that run into square walls |
| `tilted_box`, `tilted_box_far` | 10 mm box (a user's design): back and divider tilted 10°, cut square, standing on the bottom along one edge (edge-contact extension); the divider's tabs pass through the walls; a 45° brace passes through the bottom (split). `_far` is the same 1 m from the origin (`test_angled.py`) |
| `slant_dado`, `slant_dado_10` | 10 mm box with a divider leaning 45° / 10°, hidden dados in the side walls whose top edge crosses the groove at a slant (`test_dado.py`) |
| `slant_rest`, `slant_rest_raised` | a board leaning at 45° standing in slots in a bottom (angled tabs), or passing through a raised bottom (angled split) |
| `corner_*`, `dividers_*` | geometry of the user's real CAD exports: a box corner (back, right wall, bottom) and a box with crossing dividers; `_overlap` / `_butt` (plates run to the edge, or stop at faces); `_raised`: the bottom 40 mm up |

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
`tests/test_angled.py` angled joints: every part square-cut (full, flush, shared
splits), flush vs full ends, slot width, corner owner, fallback to flush next to
another part, split halves, no dado at an angle.
`tests/test_machines.py` covers laser/CNC: threshold and per-material choice, kerf only on
the laser, older files, per-machine sheets and spacing, file names, cache keys, CLI.
`tests/test_app.py` drives the app offscreen: Materials tab, Settings…, the Export menu, the settings tabs and sections, issue levels and colour swatches.
`tests/test_export.py` covers file names, stale-file cleanup, layers and colours;
`tests/test_relief.py` the corner reliefs and reach check.
`tests/test_project.py` covers project files: round trip, relative paths when
the folder moves, the absolute fallback, bad files, the CLI, and the app's
save/open/unsaved-changes flow (offscreen, dialogs patched). `tests/conftest.py`
creates one `QApplication` for the run, because `text.py` would otherwise
create a bare `QGuiApplication` that widgets can't use.

**Adding a case from a real file:**
1. Measure its bodies (print `bbox` per solid).
2. Rebuild them with `box(...)` in `models.py`, using the names the file
   has (e.g. `Body 01`, `Body 01 (1)`).
3. Add the expected counts to `EXPECTED`.

Don't commit user exports.

## 10. Packaging

One PyInstaller spec (`packaging/VectorJoint.spec`) for all three systems, and one
build script per system. Each script:

1. installs `uv` if missing; uv fetches Python 3.12
2. creates a venv in `build/venv` and installs the requirements plus pyinstaller
   and pytest (and Pillow on Windows, for the icon)
3. runs the tests (skip with `SKIP_TESTS=1`)
4. runs PyInstaller
5. packages the result.

| | macOS | Windows | Linux |
|---|---|---|---|
| Script | `build_mac.sh` | `build_windows.ps1` | `build_linux.sh` |
| Result | `VectorJoint.app`, `VectorJoint.dmg` | `dist\VectorJoint\`, `VectorJoint-windows-x64.zip`, `VectorJoint-Setup.exe` (Inno Setup 6, `packaging/windows/VectorJoint.iss`) | `VectorJoint-<arch>.AppImage`, `VectorJoint-linux-<arch>.tar.gz` |
| Icon | `iconutil` on `packaging/AppIcon.iconset` | `.ico` made by the spec from the same PNGs (Pillow) | the iconset's 256/512 px PNGs |
| Command line | `VectorJoint.app/Contents/MacOS/VectorJoint cli …` | `vectorjoint-cli.exe …`: a console twin of `VectorJoint.exe` (a windowed program can't print), same libraries | `VectorJoint-<arch>.AppImage cli …` |
| File types | `Info.plist`: `.vectorjoint` (owner), `.step`/`.stp` (Open With) | the installer: `.vectorjoint` opens in VectorJoint, `.step`/`.stp` in *Open with* (per user, `HKA`) | `vectorjoint.desktop` (MimeType) and `vectorjoint-mime.xml` in the AppImage, used by desktop integration tools |
| Signing | ad hoc (`VECTORJOINT_SIGN_ID` sets a real identity) | none: SmartScreen warns on first start | none needed |

`packaging/vectorjoint_app.py` is the entry point: `cli` as the first argument,
or an executable named `vectorjoint-cli*`, runs the command line. Each script ends
with a smoke test: the packaged command line exports `examples/butt_box.step`.

* **macOS signing** happens on a clean `ditto --noextattr` copy in a temp folder,
  because Finder/iCloud metadata on the Desktop makes `codesign` fail with
  *"resource fork, Finder information, or similar detritus not allowed"*.
* **Windows installer:** per user by default (`PrivilegesRequired=lowest`, into
  `%LOCALAPPDATA%\Programs\VectorJoint`); an administrator can choose all users.
  The script only makes it when Inno Setup 6 is installed.
* **Linux:** the AppImage is made with `appimagetool` (downloaded from GitHub
  into `build/`) and `--appimage-extract-and-run`, so no FUSE is needed to
  build. Qt's wheels need glibc 2.34 (x86_64) or 2.39 (ARM), which sets the
  oldest distributions it runs on. `AppRun` starts `usr/lib/VectorJoint/VectorJoint`.
  `app.setDesktopFileName("vectorjoint")` ties the window to the desktop entry.
* **Harmless output:**
  * PyInstaller's own signing warning (macOS)
  * `Failed to collect submodules for 'OCP.TopoDS.TopoDS'`
  * appimagetool's suggestion to submit the AppImage to its catalogue
* **CI:**
  * `.github/workflows/tests.yml`: the test suite on Linux and Windows, on every
    push to `main` that changes code, tests, examples or requirements. macOS is
    left out because GitHub counts a macOS minute as ten.
  * `.github/workflows/build.yml`: all five builds (macOS arm64 and x86_64,
    Windows x64, Linux x86_64 and aarch64) as downloadable artifacts. Runs for
    `v*` tags, by hand, and on pushes that change `packaging/`. Tests are
    skipped there (`SKIP_TESTS=1`); the smoke test still runs.
  * **Releases:** for a `v*` tag, the `release` job of `build.yml` collects the
    five builds, names them for people (`VectorJoint-macOS-AppleSilicon.dmg`,
    `VectorJoint-Windows-Setup.exe`, …) and creates a GitHub Release with
    `packaging/release-notes.md` as its text; `v0.*` versions are marked as
    pre-releases. To publish a version: set `__version__` in
    `vectorjoint/__init__.py` (and `pyproject.toml`), push, then push the tag
    (`git tag v0.2.0 && git push origin v0.2.0`), or on GitHub: **Releases ▸
    Draft a new release**, a new tag `v0.2.0`, **Publish**. The job then adds
    the files to that release (about 10 minutes later) and fills in its text if
    it was left empty. (Coding-assistant sessions may not be allowed to push tags.) If one build job fails (GitHub
    sometimes has no Intel Mac free), use **Re-run failed jobs** on the run.
* **Licenses.** VectorJoint is MIT (`LICENSE`; the name and logo excluded).
  `THIRD-PARTY-NOTICES.md` lists what the packaged app contains. The spec's
  `license_datas` bundles both, the full LGPL/GPL texts and the Open CASCADE
  exception (`packaging/licenses`), and the license files of every package in
  `requirements.txt` and its dependencies into the app's `licenses` folder.
  When adding a dependency, check its license and add it to the notices.
* **Feedback:** `.github/ISSUE_TEMPLATE/problem.yml` is the bug report form; it
  warns testers that STEP files contain their user name and paths.
* **Distribution.** Without paid signing, macOS asks for right-click ▸ Open and
  Windows shows a SmartScreen warning on first start (§11).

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
6. **Angled joints** beyond the simple cases (§5.2a): more than one angled pair
   in a 3-way corner (no square plate to own it), angled dados, bevelled
   free edges (still cut at the mid-thickness outline).
7. **Distribution signing.** macOS: Developer ID + notarization. Windows: a
   code-signing certificate, or Azure Trusted Signing (§10).
8. **Engraving font.** Part names are outlined from Helvetica, which each system
   substitutes differently (Arial on Windows, usually Nimbus Sans or Liberation
   Sans on Linux), so the labels' shapes differ slightly between systems. A font
   bundled with the app would make them identical.

## 12. Conventions

* The engine (everything outside `app/`) has no Qt dependency, except `text.py`
  for label outlines.
* Every geometry change must keep `test_joints_are_valid` green for all
  models. It checks the invariants in §2.
* Keep user-visible wording plain: the app's audience are makers, not CAD engineers.

## 13. Name and brand

* **Logo kit** in `docs/brand` (the designer's README there has the rules:
  clear space, minimum size, never recolour or rotate the mark). The app uses
  PNG copies from `vectorjoint/app/resources` (`theme.logo`, light and dark
  variants: start screen, About box, window icon when run from source and on
  Linux); the app icons on all three systems come from
  `packaging/AppIcon.iconset` (§10).
* **App icon:** the designer's two pieces on a cream tile: the gap between them is
  filled with cream (`#F3ECDD`, a rounded square under the pieces in
  `docs/brand/vectorjoint-app-icon-1024.svg`), so the icon has no see-through
  slit. The pieces' own pixels are the designer's.
* **Colours:** navy `#17213B`, laser orange `#FF5A1F`, cream `#F3ECDD`. In the
  3D view orange is the first part colour; navy (light mode) and cream (dark
  mode) are the ink: edges and part labels, with the selected part's label
  navy on orange. Navy is no part colour (its edges and shading disappear),
  nor is cream (it vanishes on the light background).
* **Screenshots** for the README: `build/venv/bin/python packaging/screenshots.py` on a Mac
  (the venv `packaging/build_mac.sh` made; `.venv/bin/python` if you set one up yourself);
  on a Mac it gives the real look. Elsewhere it needs a display with OpenGL 3.3
  (`xvfb-run` with Mesa on a headless Linux).

## 14. Windows, Linux and macOS

What differs between the systems is kept in `app/system.py` and the packaging:

* **Menus.** Qt moves Settings… (`PreferencesRole`) and About into the app menu on
  macOS; elsewhere they stay in Edit and Help. Text that names the menu uses
  `system.SETTINGS_MENU`. File ▸ Quit (Exit on Windows) exists only outside
  macOS. Shortcuts are written `Ctrl+…` in code; Qt shows them as ⌘ on macOS.
* **Reveal.** `system.reveal`: Finder (`open -R`) and Explorer (`/select,`)
  select the file; on Linux the folder opens. The action is called Show in
  Finder / Show in Explorer / Show Folder.
* **Project paths** are written with `/` (`project._rel`) and read with either
  separator (`project._native`), so a project folder moves between systems.
* **Files in use.** Windows can't delete or overwrite a file another program has
  open (a cut file loaded in the laser software). `export.remove_old_files`
  stops the export with a message naming the files, before writing anything,
  instead of leaving a stale sheet behind; a file that can't be written says
  the same.
* **OpenGL.** The 3D view needs OpenGL 3.3 core. If it can't start (old
  driver, virtual machine, remote desktop), it says so in its place, and the
  rest of the app works. On Windows it also sets `software_opengl` in QSettings:
  the next start uses Qt's software OpenGL (`opengl32sw.dll`, part of Qt), slow
  but complete. `VECTORJOINT_SOFTWARE_OPENGL=1` forces that.
* **Windows taskbar.** `main._windows_setup` sets an AppUserModelID, so the
  taskbar shows VectorJoint's icon (not Python's) when run from source.
* **Examples** are copied into the Documents folder as the system reports it
  (`QStandardPaths`; on Windows that may be in OneDrive).
* **Windows status.** The whole test suite passes on Windows in CI (§10) and the build
  workflow makes the installer and zip, with the smoke test, but nobody has
  used the app on a Windows PC yet. To check by hand: install, open an example,
  orbit the 3D view, export, open a `.vectorjoint` project by double-click,
  Show in Explorer, dark mode (Settings ▸ Personalisation ▸ Colours), and a
  display at 150 % scaling. The style sheet (`theme.py`) was tuned on macOS.
