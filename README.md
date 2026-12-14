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
   | Edge of one plate in the middle of another (shelf in a side, divider in a floor) | **Tabs through slots**, or on the CNC optionally a **hidden dado** (the edge sits in a groove, see below) |
   | Plates cross each other (egg crate, crossing dividers) | **Cross-halving**, slots from opposite edges |
   | A plate passes right through another, so no halving slot can open to an edge (raised bottom through dividers) | **Split**: the smaller plate is cut into two halves (e.g. *Divider (upper)* / *(lower)*). *Alternating tabs* (default): the halves' full-length tabs take turns through the slots in the bigger plate. *Shared slots*: every slot holds a tab of each half, each reaching to the middle of the bigger plate. *Flip* splits the other plate instead. If you modelled the halves yourself (no-overlap style), they get the same tabs |
   | Two parts of the same thickness lie in one plane and meet edge to edge (a bottom or table top made of two boards) | **Dovetail keys**, like puzzle pieces: rounded dovetail-shaped keys on one part (or alternating) lock into sockets in the other, only where they keep clear of the seam's ends, other joints, holes and edges (see below) |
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
   separate engrave layer (blue, versus red for cut; colours are configurable).
   On the CNC, inside corners get dogbone or T-bone reliefs.

## The app (macOS)

* Open, or drop, a STEP file or a Tabsmith project; Finder's **Open With** works too.
* **File ▸ Open Example**: a few designs to try (a finger-jointed box, a shelf
  with tabs and slots, an 18 mm cabinet with hidden dados, a box with pockets,
  a two-piece bottom and a table top joined by dovetail keys, an egg crate, a raised bottom through split dividers, two thicknesses). Each
  is copied into `Documents/Tabsmith Examples` as a project with the settings
  it shows off, so you can change and export it; an existing copy is kept.
* **3D** view: orbit, pan, pinch-zoom, explode slider, click a part to find it
  on the sheets. Select a joint in the **Joints** list to highlight it.
* **Sheets** view: exactly what will be exported.
* **Materials** list: every sheet thickness in the design and the machine that
  cuts it, **Laser** or **CNC** router. *Auto* follows the threshold in
  Tabsmith ▸ **Settings…** (by default, materials thicker than 6 mm go to the
  CNC). Each machine gets its own sheets and files, with its own settings.
* **Joints** list: per joint, override the type (fingers, tabs, dado, halving,
  split with alternating tabs or shared slots, butt, none), the number of segments, or flip which plate gets which fingers.
* **Parts** list: leave parts out, set a quantity, or set a corner priority.
* **Sheets** list: every sheet with its machine, material, size, number of
  parts and how much of it is used. Select one to zoom to it.
* **Watch File** (on by default): when you re-export the STEP from Shapr3D,
  Tabsmith reloads it. With **Auto-Export** on, it also rewrites the cut files.
* **Export to** (top of the settings panel): where Export and Auto-Export write
  the cut files. *Choose…* picks a folder and file name; *Next to STEP File*
  goes back to the default (`design_cut…` beside the STEP file). It's kept
  per STEP file, or in the project. *Export As…* sets it too.
* **File ▸ Export 3D (STEP)**: the finished parts (joints, corner reliefs,
  pockets and screw holes cut) as STEP files, next to the cut files:
  `design_cut_assembled.step` with every part where it is in the design, and
  one file per sheet, named like the cut files, with the parts where they lie
  on it (on z = 0, side A up, in the same coordinates as the DXF), e.g. for
  CAM from 3D or a check in your CAD program. Parts are at their true size
  (kerf compensation only changes the 2D files). Old sheet files are removed
  as with the cut files.
* **Settings panel**: joint settings are shared by both machines (a joint can
  connect a laser part with a CNC part). Cutting, layout and output settings
  are on a **Laser** and a **CNC** tab.
* **Tabsmith ▸ Settings…** (⌘,): the CNC threshold, which applies to every
  design, and the default settings for designs you open for the first time.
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
tabsmith design.step --cnc-above 6 --cnc-sheet 2500x1250 --tool 6
tabsmith design.step --step                 # also the finished parts as STEP (assembled + per sheet)
```

`--sheet` and `--kerf` are laser settings; `--cnc-sheet` and `--tool` are CNC
settings; `-f` and `--no-labels` apply to both.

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
| Split joints | Where a plate passes right through another and is cut in two: **Alternating tabs** (the halves take turns, full-length tabs) or **Shared slots** (each slot holds a tab of each half, meeting in the middle; half the finger clearance is left between them). |
| Edge-to-edge joints | **Dovetail keys** (default) or **None**, for parts of the same thickness meeting edge to edge in one plane. |
| Dovetail keys | **All on one part** (default): the bigger part gets all the keys, the other keeps a straight edge with sockets, so parts nest closer on the sheet. **Alternating**: the keys take turns. |
| Dovetail depth / width | How far a key reaches into the other part, and its width at the end (it narrows to 1/1.4 of that at the seam). **Auto**: depth 2.5 × thickness, at least 8 mm and 8 corner radii; width 1.4 × depth. |
| 3-way corners go to | Largest part, or the part with the highest priority (Parts list). |
| Extend butt joints | Treat plates touching another plate's face as going through it. |
| **Laser** | |
| Kerf: Compensate in Tabsmith | **Off** (default): parts are exported at their true size and LightBurn's Kerf Offset, stored with your material settings, does the rest. **On**: outlines are offset by half the kerf here; switch Kerf Offset off in LightBurn. |
| Kerf by thickness | Used with *Compensate in Tabsmith*: kerf per material thickness, e.g. `3: 0.1, 6: 0.15`. *Other thicknesses* covers the rest. |
| Sheet width / height | Your bed or stock size (default 750 × 460 mm). Height "Unlimited" makes one strip. |
| Format | SVG, DXF or both. Always one file per sheet. |
| Sheet info text | Writes the sheet's description (machine, thickness, sheet n of N, size, parts) above the sheet on a separate `INFO` layer, for reference only. |
| Colours | Colour of each layer (cut, part names, sheet outline, sheet info). Some laser and CAM software maps colours to operations. |
| **CNC** | |
| Tool diameter | End mill diameter (default 6 mm). Parts are never closer than this, whatever *Part spacing* says. Parts are exported at their true size: your CAM software offsets the tool path. |
| Sheet width / height | Stock sheet size (default 2500 × 1250 mm). |
| Part spacing / margin | Default 10 mm each. |
| Corner reliefs | **Dogbone** (default): a tool-sized circle on each inside corner's bisector. **T-bone**: the circle extends the longer wall, so that wall stays straight. **None**: corners stay rounded by the tool. |
| Relief at | **Joint corners** (default): only corners of fingers, slots and notches. **All inside corners**: decorative cutouts too. |
| T-joints | **Tabs and slots** (default) or **Hidden dado**: a part whose edge ends on the face of a CNC part sits in a groove milled into that face. See *Dados* below. |
| Dado depth / setback | Groove depth as a share of the grooved part's thickness (default 33 %); how far the tongue stops short of each end of the joint (default 10 mm). |
| Screw holes | Off by default. Drill holes in every part, to screw the sheet to the spoilboard before cutting: parts stay held down without tabs. Layer `DRILL` (circles). See below. |
| Drill diameter / Distance to cuts / Max. distance to a screw | Hole size (default 4 mm); minimum distance from a hole's edge to any cut, leaving room for the screw head or washer (default 8 mm); no point of a part farther than this from a screw (default 300 mm). |
| Format | DXF by default, without engraved names. |
| Inside cuts on their own layer | On (default): outlines on `CUT_OUTSIDE`, holes and slots on `CUT_INSIDE`, each with its own colour. Off: everything on `CUT`. |

Joint settings and *Thickness tolerance* are shared by both machines; layout
and output settings exist once per machine.

**Output files.** One file per sheet, named so you can tell them apart without
opening them:

```
box_laser_3mm_sheet1of2_750x460mm_5parts.svg
box_cnc_18mm_sheet1of1_2500x1250mm_3parts_tool6mm.dxf
box_laser_3mm_sheet1of1_750x460mm_4parts_kerf0.15mm.svg   (kerf compensated in Tabsmith)
```

i.e. design, machine, thickness, sheet n of N (per machine and thickness),
sheet size, number of parts, and the tool or the kerf the outlines were made
for. Before writing, Tabsmith deletes its own older files for the same design
(exactly this naming pattern) so no stale sheet is left behind; other files are
never touched.

**CNC corners.** A round end mill can't cut a sharp inside corner, so on CNC
materials Tabsmith cuts a relief into each inside corner of a joint (a
*dogbone* or *T-bone*, see the CNC settings) and fingers and slots close fully.
Edge cases:

* A slot or notch narrower than the tool (a 3 mm slot for a 3 mm tab, cut with
  a 6 mm tool) can't be cut at all. It gets no relief; the Sheets preview shows
  the area the tool can't reach hatched, and the Issues tab says which joint
  it is and the largest tool that would work (or cut that material on the laser).
* A slot exactly as wide as the tool gets reliefs on both ends.
* Arcs and round holes tighter than the tool are reported the same way.
* If reliefs would cut a part in pieces, they are left out and the Issues tab says so.

**Screw holes (CNC).** Drill the `DRILL` layer first, screw the sheet to the
spoilboard through the holes, then cut: every part stays held down after its
outline is cut, so no holding tabs to clean up. Tabsmith places them per part:

* only where the hole keeps *Distance to cuts* from the outline and from every
  hole and slot;
* two per part, as far apart as possible: at diagonally opposite corners of a
  rectangular part (the ends of an L), where they best stop the part from
  turning while its outline is cut;
* more on big parts, spread evenly, until no point of the part is farther than
  *Max. distance to a screw* from one. Parts up to about that size get just
  the two corner holes;
* parts too narrow for even one hole, or with room for only one, are listed in
  the Issues tab; hold those down another way.

The Sheets preview shows the holes, like every layer, in the colour set for it.
Areas the tool can't reach are hatched. The 3D view shows the screw holes too.

**Pockets (CNC).** Pockets in the model (areas milled to a depth, not through,
e.g. a 50 mm grip recess 10 mm deep in an 18 mm front) are recognised and go
on their own layers, one per side and depth: `POCKET_A_10mm`,
`POCKET_B_5mm`, … (one colour for all, set under *Colours*).

* **Side A** faces up on the sheet, **B** faces down. A part with pockets on one
  side only is laid out with that side up, so all its pockets are on A. A
  part with pockets on both sides gets A and B; B pockets are drawn as seen
  from A (mirror them in your CAM software when you turn the sheet over).
* Pockets on opposite sides may overlap; the material left between them is kept.
* Inside corners of pockets get corner reliefs with *Relief at: All inside
  corners* (like any other cutout that isn't a joint), cut only as deep as the
  pocket. Areas of a pocket the tool can't reach are hatched and listed in Issues.
* Screw holes keep *Distance to cuts* from pockets too.
* For now, only pockets clear of the part's edges and joints are supported,
  plus the grooves of dado joints (below). Others (a rabbet along an edge, a
  groove you modelled yourself) are left out, listed in Issues, and the part
  is cut full thickness there.
* Laser materials can't be pocketed: their pockets are left out, with a note.

The Sheets preview fills pockets in the pocket colour; B pockets have a dashed
outline.

**Dovetail keys.** Where two parts of the same thickness lie in one plane and
share a straight edge (and that edge has no other joint), Tabsmith joins them
with dovetail-shaped keys: each key is a tab of one part, narrow at the seam
and wider at its end, locking into a matching socket in the other. By default
all keys are on the bigger part (*Flip* in the Joints list swaps), so only one
part's outline grows; *Alternating* makes them take turns. Keys and sockets
stay a margin (a key's depth, at least 2 × thickness, four corner radii and
5 mm) away from the seam's ends, from other joints, from holes and from the
parts' edges, so no thin strip of material is left; a seam with no room for a key stays a plain
butt seam, with a note. All key corners are rounded: by the tool radius on the
CNC (so no reliefs are needed), and by a third of the thickness (0.5 to 2 mm)
on the laser. The finger *Clearance* is left around each key. Per joint, set
the number of keys, *Flip* which part gets them, or *Leave as is*. Modelled
seams only: a large plate isn't cut into pieces to fit a sheet.

**Dados (CNC).** With *T-joints: Hidden dado* (or *Dado* for one joint in the
Joints list), a shelf or divider isn't held by tabs through slots: its edge
sits in a groove milled into the other part, so nothing shows on the far side.
Model it as before (the shelf stops at the side's face, or runs into it).

* The dados are *hidden*: the shelf keeps a tongue that stops *Dado setback*
  short of both ends of the joint, and its shoulders sit on the face. The
  groove is a closed pocket that never reaches an edge or another joint, so
  nothing shows from the front either.
* The groove is as wide as the inserted part plus *Finger clearance*, *Dado
  depth* deep and as long as the tongue. Layer `POCKET_A_…`, the grooved face up.
* Corner reliefs work as everywhere else: the groove's corners and the steps
  at the tongue's ends get dogbones or T-bones, in the files and the 3D view.
  T-bones keep them out of sight: they run along the groove and into the
  tongue's end. Dogbones can show as a small notch at the ends of the joint.
* A part with grooves in both faces gets a note in the Joints list: it has to
  be machined from both sides (its B pockets).
* A T-joint stays tabs and slots where a hidden dado doesn't work: the grooved
  part is cut on the laser, the groove would be narrower than the tool or
  leave less than 2 mm to an edge, or the joint is shorter than twice the
  setback plus two tool diameters. Asking for a dado on such a joint, or on
  one that isn't a T-joint, leaves a note.
* Assembly is the same as with tabs and slots: the shelf goes straight in,
  it can't slide in from the front.

## LightBurn

Import the SVG (or DXF): cuts are pure red and land on LightBurn layer 02, part
names are pure blue and land on layer 01 (set it to Line at low power, or Fill,
for engraving). Sizes are in millimetres, so nothing needs scaling. Apply your
material preset to layer 02 and its Kerf Offset takes care of the fit.

These are the default colours; change them under *Colours* in the Laser and CNC
settings if your software expects others. The optional sheet info text and
sheet outline are for reference: set those layers to Output off.

## Modelling tips

* One body per part, each a flat plate. Holes, cutouts and rounded corners are fine,
  and so are flat-bottomed pockets for the CNC (see Pockets above).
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
