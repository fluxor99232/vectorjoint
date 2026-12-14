# Tabsmith

Finger joints, tab-and-slot joints and cross-halvings for laser cutting, straight
from a STEP file. Model plain plates in Shapr3D (or any CAD tool), export STEP,
and Tabsmith adds the joints, lays every part out flat and writes SVG/DXF for
your laser software.

![3D preview](docs/preview-3d.png)
![Sheet layout](docs/preview-sheets.png)

## What it does

1. **Finds the plates.** Every body whose two largest parallel faces are one
   thickness apart is a sheet part. Several thicknesses in one design are fine:
   each gets its own sheets and files.
2. **Finds the joints.** Wherever two plates meet:
   | Situation | Joint |
   |---|---|
   | Edge meets edge (box corner) | **Finger joint** |
   | Edge of one plate in the middle of another (shelf in a side, divider in a floor) | **Tabs through slots** |
   | Plates cross each other (egg crate, crossing dividers) | **Cross-halving**, slots from opposite edges |
   | A plate passes right through another, so no halving slot can open to an edge (raised bottom through dividers) | **Split**: the smaller plate is cut into two halves (e.g. *Divider (upper)* / *(lower)*) whose tabs alternate through slots in the bigger one. *Flip* splits the other plate instead. If you modelled the halves yourself (no-overlap style), they get the same alternating tabs |
   | Three plates meet at a corner | Corner cube goes to one plate; the finger patterns of all three joints are arranged around it so nothing comes loose |
   Joints may be modelled either way:
   * **Butt joints** (one plate stops at the face of the other, the natural way in
     Shapr3D): the plate is automatically extended through the other.
   * **Overlapping** plates (both run to the outer edge, Onshape Laser Joint style).
3. **Makes every joint physically valid.** Each bit of space shared by several
   plates is given to exactly one of them, so the finished parts never overlap and
   no material goes missing. The test suite checks both on every sample model.
4. **Flattens, compensates kerf, nests, exports.** Outlines keep true arcs and
   circles (DXF LWPOLYLINE bulges / SVG arcs), optionally offset by half the kerf, packed
   onto sheets of your laser bed's size, and labelled with the part name on a
   separate engrave layer (blue, versus red for cut).

## The app (macOS)

* Open, or drop, a STEP file or a Tabsmith project; Finder's **Open With** works too.
* **3D** view: orbit, pan, pinch-zoom, explode slider, click a part to find it
  on the sheets. Select a joint in the **Joints** list to highlight it.
* **Sheets** view: exactly what will be exported.
* **Joints** list: per joint, override the type (fingers, tabs, halving, split, butt,
  none), the number of segments, or flip which plate gets which fingers.
* **Parts** list: leave parts out, set a quantity, or set a corner priority.
* **Watch File** (on by default): when you re-export the STEP from Shapr3D,
  Tabsmith reloads it. With **Auto-Export** on, it also rewrites the cut files.
* Settings and overrides are saved next to the design as
  `design.tabsmith.json`, so they survive every re-export. They are keyed by
  part names. Shapr3D calls every body "Body 01" unless you rename it, so
  Tabsmith names unnamed parts from their position: Bottom/Top/Shelf,
  Front/Back/Divider, Left/Right/Partition. Renamed bodies keep your names.
* **Projects** (File ▸ **Save Project**, ⌘S): save a design as a `.tabsmith`
  file and open it again later. A project links to the STEP file (it isn't
  copied, so re-exports from Shapr3D and Watch File still work) and keeps all
  settings, joint and part overrides, and where the cut files go. Use several
  projects for one STEP file to keep variants, e.g. 3 mm plywood and 6 mm
  acrylic. While a project is open, changes go into the project (the window
  shows unsaved changes, and Tabsmith asks before you lose them) instead of
  `design.tabsmith.json`. Keep the project in the same folder as the STEP file
  (or below it), and the folder can be moved or shared as a whole; if the STEP
  file can't be found, Tabsmith asks you to locate it.
* **Issues** tab: anything that needs a look (parts that don't fit the sheet,
  joints that can't be assembled, non-90-degree joints, and so on).

### Build the app

On a Mac (Apple Silicon or Intel):

```bash
packaging/build_mac.sh
```

This creates `dist/Tabsmith.app` and `dist/Tabsmith.dmg`. Nothing needs to be
installed first: the script gets [`uv`](https://docs.astral.sh/uv/) if it is missing,
and uv downloads its own Python. It takes 5–15 minutes and about 3 GB of free disk.
The app is ad-hoc signed, which is enough to run it on the Mac that built it; on
another Mac, right-click it and choose **Open** the first time. It is large (about 1 GB unpacked) because it carries the full Open
CASCADE geometry kernel.

Alternatively push the repo to GitHub and run the **Build macOS app** workflow
(`.github/workflows/build-mac.yml`). It builds DMGs for Apple Silicon and Intel.

### Run without building

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m tabsmith                  # the app
.venv/bin/python -m tabsmith design.step      # command line
```

This also works on Windows and Linux.

## Command line

```bash
tabsmith design.step                        # -> design_cut.svg
tabsmith design.step -f both --sheet 750x460 --kerf 0.1
tabsmith design.step --watch                # re-export whenever the file changes
tabsmith design.tabsmith                    # a saved project: its STEP file, settings and output
```

Inside the app bundle: `Tabsmith.app/Contents/MacOS/Tabsmith cli design.step --watch`.

The command line reads the same `design.tabsmith.json` as the app, so you can
tune joints in the app and batch-export from a script.

## Settings

| Setting | Meaning |
|---|---|
| Finger width | Target finger length along the edge. Auto = 3 × thickness (min. 6 mm). Counts are odd/even as the corners require. |
| Minimum fingers | Lower bound per edge. |
| Tab width | Tab length in tab-and-slot joints. |
| Finger clearance | Extra gap per side along each finger. |
| Halving split | Where crossing slots meet (0.5 = half way). |
| 3-way corners go to | Largest part, or the part with the highest priority (Parts list). |
| Extend butt joints | Treat plates touching another plate's face as going through it. |
| Kerf compensation | **In LightBurn** (default): parts are exported at their true size and LightBurn's Kerf Offset, stored with your material settings, does the rest. **In Tabsmith**: outlines are offset by half the kerf here; switch Kerf Offset off in LightBurn. |
| Kerf by thickness | Used with *In Tabsmith*: kerf per material thickness, e.g. `3: 0.1, 6: 0.15`. *Other thicknesses* covers the rest. |
| Sheet width / height | Your bed or stock size (default 750 × 460 mm). Height "Unlimited" makes one strip. |
| Format | SVG, DXF or both; optionally one file per sheet. |

## LightBurn

Import the SVG (or DXF): cuts are pure red and land on LightBurn layer 02, part
names are pure blue and land on layer 01 (set it to Line at low power, or Fill,
for engraving). Sizes are in millimetres, so nothing needs scaling. Apply your
material preset to layer 02 and its Kerf Offset takes care of the fit.

## Modelling tips

* One body per part, each a flat plate. Holes, cutouts and rounded corners are fine.
* Plates should meet at 90°. Other angles still get joints, but the laser cuts
  square edges, so Tabsmith warns about them.
* A plate that only partly enters another (a blind dado) can't be laser cut:
  Tabsmith flags it in Issues.
* If a joint comes out the wrong way round, use **Flip** in the Joints list.
  The choice is kept for that pair of body names.

## Project layout

```
tabsmith/
  stepio.py     STEP import with body names (XCAF)
  plates.py     plate recognition
  joints.py     butt extension, overlap analysis, classification, finger layout, cuts
  flatten.py    mid-plane section -> loops of lines and true arcs, kerf offset
  layout.py     orientation, MaxRects nesting, label placement
  export.py     DXF (ezdxf) and SVG writers
  pipeline.py   staged pipeline with caching (layout changes don't redo the 3D work)
  project.py    .tabsmith project files (linked STEP, settings, output path)
  cli.py        command line + watch mode
  app/          PySide6 app: OpenGL 3D view, sheet view, tables, settings
tests/          sample models (also in examples/) and end-to-end validity tests
packaging/      PyInstaller spec, macOS build script, icon
```

Run the tests with `python -m pytest tests`.

Continuing development? Start with the **[developer guide](docs/DEVELOPMENT.md)**:
how the joint engine works, what has been verified, known quirks and open ideas.
