<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/vectorjoint-lockup-on-dark.svg">
    <img src="docs/brand/vectorjoint-lockup.svg" alt="VectorJoint" height="64">
  </picture>
</h1>

Finger joints, tab-and-slot joints, cross-halvings and dados for parts cut from
sheet material, on a laser cutter or a CNC router, straight from a 3D model. Model
plain plates in any CAD program, export a STEP file, and VectorJoint adds the
joints, lays every part out flat on your sheets and writes SVG or DXF files for
your laser or CAM software (and STEP, for CAM from 3D).

For macOS, Windows and Linux. **This is a preview:** please try it and
[report anything odd](../../issues/new/choose). Downloads are on the
[Releases](../../releases) page.

![VectorJoint: the 3D view with a part selected and the parts pulled apart](docs/screenshot-main.png)
![The sheets, ready to export](docs/screenshot-sheets.png)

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
   | Two plates meet at an angle (e.g. a tray front leaning out at 45°) | The same joints as at 90° (fingers, tabs, splits with alternating tabs or shared slots, halvings), **cut square**: laser and CNC can only cut square to the sheet, so every slot is made wide enough for the slanted finger or tab and shoulders are set back. That leaves small wedge-shaped gaps: glue these joints. *Angled fingers* sets whether the ends fill the slot (a corner sticks out past the far face) or stay flush. At a 3-way corner, the corner cube goes to the part that is square to the other two, and a square part the joint runs into (a side wall) fills the corner. See *Modelling slanted parts* below |
   | Three plates meet at a corner | Corner cube goes to one plate; the finger patterns of all three joints are arranged around it so nothing comes loose |
   Joints may be modelled either way:
   * **Butt joints** (one plate stops at the face of the other, the natural way to
     model): the plate is automatically extended through the other.
   * **Overlapping** plates (both run to the outer edge).
3. **Makes every joint physically valid.** Each bit of space shared by several
   plates is given to exactly one of them, so the finished parts never overlap and
   no material goes missing. The test suite checks both on every sample model.
4. **Flattens, compensates kerf, nests, exports.** Outlines keep true arcs and
   circles (DXF LWPOLYLINE bulges / SVG arcs), optionally offset by half the kerf, packed
   onto sheets the size of your laser bed or CNC stock, and labelled with the part
   name on a separate engrave layer (blue, versus red for cut; colours are
   configurable). On the CNC, inside corners get dogbone or T-bone reliefs.

## The app

Shortcuts are written the macOS way: on Windows and Linux, ⌘ is Ctrl and ⇧ is
Shift (⌘O is Ctrl+O). **Settings…** is in the VectorJoint menu on macOS and in
the Edit menu on Windows and Linux.

* **Load Model…** (⇧⌘O) loads a model (a STEP file); **Open Project…** (⌘O)
  opens a VectorJoint project. Each has its own recent list (*Load Recent Model*,
  *Open Recent Project*). Dropping either on the window and **Open With** in
  the file manager work too. With a project open, Load Model makes the project use that
  model from now on (its settings stay; Save Project keeps the change).
  **File ▸ New Project** (⌘N) starts over (it offers to save an edited project
  first).
* **File ▸ Open Example**: a few designs to try (a finger-jointed box, a shelf
  with tabs and slots, an 18 mm cabinet with hidden dados, a box with pockets,
  a two-piece bottom and a table top joined by dovetail keys, an egg crate, a raised bottom through split dividers, a tray with a 45° front, a book rest with angled tabs, two thicknesses). Each
  is copied into `Documents/VectorJoint Examples` as a project with the settings
  it shows off, so you can change and export it; an existing copy is kept.
* **3D** view: orbit, pan, pinch-zoom, explode slider, click a part to find it
  on the sheets. Select a joint in the **Joints** list to highlight it.
* **Sheets** view: exactly what will be exported.
* **Materials** list: every sheet thickness in the design and the machine that
  cuts it, **Laser** or **CNC** router. *Auto* follows *Cut on CNC above* in
  General ▸ Reading the model (by default, materials thicker than 6 mm go to
  the CNC). Each machine gets its own sheets and files, with its own settings.
* **Joints** list: per joint, override the type (fingers, tabs, dado, halving,
  split with alternating tabs or shared slots, butt, none), the number of segments, or flip which plate gets which fingers.
* Parts and joints carry the colour swatch of their part in the 3D view.
* **Parts** list: leave parts out, set a quantity, or set a corner priority.
* **Sheets** list: every sheet with its machine, material, size, number of
  parts and how much of it is used. Select one to zoom to it.
* The toolbar: buttons (**Load Model**, **Run Export**) run an action; check
  boxes (**Watch File**, **Auto-Export**) switch something on or off.
* Above the view, the tabs **3D**, **Sheets** and **3D and Sheets** (⌘1, ⌘2, ⌘3)
  choose what it shows; with both, the menu next to the tabs (or View ▸ Show 3D
  and Sheets) puts them **side by side** or **stacked**. Drag the divider to
  share the space; it's remembered.
* **Watch File** (on by default): when you re-export the model from your CAD program,
  VectorJoint reloads it. With **Auto-Export** on (it needs Watch File), it also
  exports again, exactly like Run Export.
* **Run Export** (⌘E, top right) writes what is checked in its menu (the ▾
  next to it), to the destination shown at the top of the menu: by default
  `design_cut…` next to the model; **Choose Destination…** picks another folder
  and file name, *Export Next to the Model* goes back:
  * **Cut Files (SVG/DXF)**: one file per sheet, in each machine's format
    (Laser and CNC tabs ▸ Cut files ▸ Format).
  * **Model, Assembled (STEP)**: the finished parts (joints, corner reliefs,
    pockets and screw holes cut) where they are in the design,
    `design_cut_assembled.step`.
  * **Model, Laid Out per Sheet (STEP)**: one STEP file per sheet, named like
    the cut files, with the parts where they lie on it (on z = 0, side A up, in
    the same coordinates as the DXF), e.g. for CAM from 3D or a check in your
    CAD program. Parts are at their true size (kerf compensation only changes
    the 2D files).
  * **Replace Existing Files** (on by default): overwrite the files of the last
    export, and delete its old sheet files so a sheet that no longer exists
    can't be cut by mistake. Before Run Export replaces anything it says which
    files and asks (you can turn the question off, and back on in Settings…); switching on Auto-Export with this on asks once, because
    Auto-Export then replaces files without asking. Off: existing files are
    never touched; when there are any, a new numbered set is written
    (`design_cut_v2…`, `design_cut_v3…`).

  These choices and the destination are kept with the design (in the project,
  or in `design.vectorjoint.json`). **Export As…** (⇧⌘E) asks for all of them,
  including the cut file format per machine, and then exports; like Save As,
  what you choose there is what Run Export and Auto-Export use from then on.
* **Settings panel**: the **General** tab has the joint settings, shared by
  both machines (a joint can connect a laser part with a CNC part), and how the
  model is read. Cutting, layout and output settings are on a **Laser** and a
  **CNC** tab; the top line of each says which thicknesses it applies to.
  Settings are grouped in sections you can fold; less used ones start folded.
  *Cut on CNC above* applies to every design, not just the open one.
* **Settings…** (⌘, on macOS): the default settings for designs you open for the first
  time.
* Settings and overrides are saved next to the design as
  `design.vectorjoint.json`, so they survive every re-export. They are keyed by
  part names. Many CAD programs call every body "Body 01" unless you rename it, so
  VectorJoint names unnamed parts from their position: Bottom/Top/Shelf,
  Front/Back/Divider, Left/Right/Partition. Renamed bodies keep your names.
* **Projects** (File ▸ **Save Project**, ⌘S): save a design as a `.vectorjoint`
  file and open it again later. A project links to the STEP file (it isn't
  copied, so re-exports from your CAD program and Watch File still work) and keeps all
  settings, joint and part overrides, and where the cut files go. Use several
  projects for one STEP file to keep variants, e.g. 3 mm plywood and 6 mm
  acrylic. While a project is open, changes go into the project (the window
  shows unsaved changes, and VectorJoint asks before you lose them) instead of
  `design.vectorjoint.json`. Keep the project in the same folder as the STEP file
  (or below it), and the folder can be moved or shared as a whole; if the STEP
  file can't be found, VectorJoint asks you to locate it. To point a project at
  another model, load the model while the project is open.
* **Issues** tab: anything that needs a look, grouped as **Errors** (parts that
  don't fit the sheet, joints that can't be assembled, overlaps), **Warnings**
  and **Notes** (for information only, e.g. an angled joint cut square). The
  tab counts errors and warnings only.

## Install

**Download** the newest version from the [Releases](../../releases) page.
The app is large (300 MB to 1 GB unpacked) because it carries the full Open
CASCADE geometry kernel.

| System | File | First start |
|---|---|---|
| macOS (Apple Silicon or Intel) | `VectorJoint-macOS-AppleSilicon.dmg` or `-Intel.dmg`: open it and drag VectorJoint into Applications | Right-click the app and choose **Open** (it isn't signed by Apple) |
| Windows 10 and 11, 64-bit | `VectorJoint-Windows-Setup.exe` (installs for you alone, no administrator needed), or `VectorJoint-Windows-x64.zip` to unpack anywhere | Windows may say it *protected your PC*: click **More info ▸ Run anyway** (the app isn't signed) |
| Linux, x86_64 or ARM (Ubuntu 22.04, Debian 12, Fedora 35 or newer) | `VectorJoint-x86_64.AppImage` (or `-aarch64`): one file, no installation | Make it executable (`chmod +x VectorJoint-*.AppImage`, or in the file's properties) and start it. To add it to the applications menu, use a tool like Gear Lever or AppImageLauncher |

The installer on Windows opens `.vectorjoint` projects with VectorJoint and offers
it in *Open with* for STEP files.

If the 3D view says it needs OpenGL 3.3 (old graphics drivers, virtual machines,
remote desktop), the rest of the app works as usual. On Windows, restart
VectorJoint: it then draws the 3D view in software.

### Build it yourself

Each script needs nothing installed beforehand: it gets [`uv`](https://docs.astral.sh/uv/)
if it is missing, and uv downloads its own Python. It runs the tests first
(about 15 minutes; set `SKIP_TESTS=1` to skip them) and needs about 3 GB of
free disk.

On a Mac (creates `dist/VectorJoint.app` and `dist/VectorJoint.dmg`, ad-hoc
signed, which is enough to run it on the Mac that built it):

```bash
packaging/build_mac.sh
```

On Windows, in PowerShell (creates `dist\VectorJoint\`, the zip, and the installer if
[Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed):

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

On Linux (creates the AppImage and a `.tar.gz` of the same app):

```bash
packaging/build_linux.sh
```

### Run from source

With Python 3.11 to 3.13, on macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m vectorjoint                  # the app
.venv/bin/python -m vectorjoint design.step      # command line
```

On Windows:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m vectorjoint                  # the app
.venv\Scripts\python -m vectorjoint design.step      # command line
```

## Command line

```bash
vectorjoint design.step                        # -> design_cut.svg
vectorjoint design.step -f both --sheet 750x460 --kerf 0.1
vectorjoint design.step --watch                # re-export whenever the file changes
vectorjoint design.vectorjoint                    # a saved project: its STEP file, settings and output
vectorjoint design.step --cnc-above 6 --cnc-sheet 2500x1250 --tool 6
vectorjoint design.step --step                 # also the finished parts as STEP (assembled + per sheet)
```

`--sheet` and `--kerf` are laser settings; `--cnc-sheet` and `--tool` are CNC
settings; `-f` and `--no-labels` apply to both.

From the installed app:

| System | Command |
|---|---|
| macOS | `/Applications/VectorJoint.app/Contents/MacOS/VectorJoint cli design.step --watch` |
| Windows | `"%LOCALAPPDATA%\Programs\VectorJoint\vectorjoint-cli.exe" design.step --watch` (installed for you alone; the zip has `vectorjoint-cli.exe` next to `VectorJoint.exe`) |
| Linux | `./VectorJoint-x86_64.AppImage cli design.step --watch` |

The command line reads the same `design.vectorjoint.json` as the app, so you can
tune joints in the app and batch-export from a script.

## Modelling slanted parts

Parts meeting at an angle work best when modelled cleanly:

![How to model slanted parts](docs/modelling-slanted.png)

* **Best:** the slanted part stands on the other part's face with a bevelled
  end (sketch the side profile and extrude), and the walls beside it follow its
  inner face (A). Running everything to the outer surface (B) works too, and
  so does a mix (C). A square end pushed into the other part is tolerated (D).
* **Parts must share material or touch face to face exactly** (VectorJoint allows
  0.02 mm). A gap makes no joint (E). One exception: a square-cut part tilted
  up to 45° whose end stands on another part's face along one edge (H) is
  extended into that part, as if it had a bevelled foot (A).
* **At a 3-way corner, one part must be square to the other two** (F): a
  slanted front with a bottom and upright sides is fine; tapered sides that
  slant as well are not supported.
* **Free edges are cut square** (G): a bevel on an edge that touches nothing is
  cut at its mid-thickness outline, so draw those square in CAD.
* After loading, check **Issues**: any parts that would still overlap are
  listed there.

## Settings

| Setting | Meaning |
|---|---|
| Finger width | Target finger length along the edge. Auto = 3 × thickness (min. 6 mm). Counts are odd/even as the corners require. |
| Minimum fingers | Lower bound per edge. |
| Tab width | Tab length in tab-and-slot joints. |
| Finger clearance | Extra gap per side along each finger. |
| Halving split | Where crossing slots meet (0.5 = half way). |
| Split joints | Where a plate passes right through another and is cut in two: **Automatic** (default: alternating tabs where each half gets at least two tabs, otherwise shared slots, so no half hangs on a single tab), **Alternating tabs** (the halves take turns, full-length tabs) or **Shared slots** (each slot holds a tab of each half, meeting in the middle; half the finger clearance is left between them). |
| Angled fingers | For parts meeting at an angle (not 90°). **Fill the slot** (default): each finger or tab reaches all the way through the other part, so one corner sticks out past its far face (at 45° in 3 mm, a wedge up to 3 mm long); where that corner would hit another part, the finger is made flush instead. **Flush**: nothing sticks out, a small wedge of the slot stays empty. The halves of a split part always fill the slot, up to the other half. |
| Edge-to-edge joints | **Dovetail keys** (default) or **None**, for parts of the same thickness meeting edge to edge in one plane. |
| Dovetail keys | **All on one part** (default): the bigger part gets all the keys, the other keeps a straight edge with sockets, so parts nest closer on the sheet. **Alternating**: the keys take turns. |
| Dovetail depth / width | How far a key reaches into the other part, and its width at the end (it narrows to 1/1.4 of that at the seam). **Auto**: depth 2.5 × thickness, at least 8 mm and 8 corner radii; width 1.4 × depth. |
| 3-way corners go to | Largest part, or the part with the highest priority (Parts list). |
| Butt joints: Extend into the face | Treat plates touching another plate's face as going through it (also a tilted part whose square end stands on the face along one edge). |
| Cut on CNC above | Materials thicker than this go to the CNC router, thinner ones to the laser (default 6 mm; *Auto* in the Materials list). Applies to every design. |
| **Laser** | |
| Kerf compensation: Offset by half the kerf | **Off** (default): parts are exported at their true size, for laser software that compensates the kerf itself. **On**: outlines are offset by half the kerf here. |
| Kerf by thickness | Used with *Kerf compensation*: kerf per material thickness, e.g. `3: 0.1, 6: 0.15`. *Other thicknesses* covers the rest. |
| Sheet width / height | Your bed or stock size (default 750 × 460 mm). Height "Unlimited" makes one strip. |
| Format | SVG, DXF or both. Always one file per sheet. |
| Sheet info: Add a line of text | Writes the sheet's description (machine, thickness, sheet n of N, size, parts) above the sheet on a separate `INFO` layer, for reference only. |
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
| Drill diameter / Distance to cuts / Max. distance | Hole size (default 4 mm); minimum distance from a hole's edge to any cut, leaving room for the screw head or washer (default 8 mm); no point of a part farther than this from a screw (default 300 mm). |
| Format | DXF by default, without engraved names. |
| Inside cuts: On their own layer | On (default): outlines on `CUT_OUTSIDE`, holes and slots on `CUT_INSIDE`, each with its own colour. Off: everything on `CUT`. |

Joint settings and *Thickness tolerance* are shared by both machines; layout
and output settings exist once per machine.

**Output files.** One file per sheet, named so you can tell them apart without
opening them:

```
box_laser_3mm_sheet1of2_750x460mm_5parts.svg
box_cnc_18mm_sheet1of1_2500x1250mm_3parts_tool6mm.dxf
box_laser_3mm_sheet1of1_750x460mm_4parts_kerf0.15mm.svg   (kerf compensated in VectorJoint)
```

i.e. design, machine, thickness, sheet n of N (per machine and thickness),
sheet size, number of parts, and the tool or the kerf the outlines were made
for. With *Replace Existing Files* on (the default), VectorJoint deletes its own
older sheet files for the same design (exactly this naming pattern, and only
the kinds of files it is writing) so no stale sheet is left behind; other files
are never touched. With it off, a new numbered set is written instead.

**CNC corners.** A round end mill can't cut a sharp inside corner, so on CNC
materials VectorJoint cuts a relief into each inside corner of a joint (a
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
outline is cut, so no holding tabs to clean up. VectorJoint places them per part:

* only where the hole keeps *Distance to cuts* from the outline and from every
  hole and slot;
* two per part, as far apart as possible: at diagonally opposite corners of a
  rectangular part (the ends of an L), where they best stop the part from
  turning while its outline is cut;
* more on big parts, spread evenly, until no point of the part is farther than
  *Max. distance* from one. Parts up to about that size get just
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
share a straight edge (and that edge has no other joint), VectorJoint joins them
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

## Using the files

* **Sizes are in millimetres**, so nothing needs scaling on import.
* **Layers and colours.** Cuts are pure red, part names pure blue (engrave them,
  or score them with a light cut), CNC drill holes and pockets each get their own
  layer and colour. Many laser and CAM programs pick the operation by colour or
  layer, so you can set each up once. Change the colours under *Colours* in the
  Laser and CNC settings if your software expects others. The optional sheet info
  text and sheet outline are for reference only: switch those layers off for
  cutting.
* **Kerf (laser).** By default parts are exported at their true size, for laser
  software that offsets the cut by half the kerf itself. If yours doesn't, turn
  on *Kerf compensation* in the Laser settings.
* **Tool (CNC).** Parts are exported at their true size, and your CAM software
  offsets the tool path. The corner reliefs are drawn for the tool diameter set
  in the CNC settings.

## Modelling tips

* One body per part, each a flat plate. Holes, cutouts and rounded corners are fine,
  and so are flat-bottomed pockets for the CNC (see Pockets above).
* Plates should meet at 90°. Other angles still get joints, but lasers and CNC
  routers cut square edges, so VectorJoint notes them in Issues.
* A plate that only partly enters another (a blind dado) can't be laser cut:
  VectorJoint flags it in Issues.
* If a joint comes out the wrong way round, use **Flip** in the Joints list.
  The choice is kept for that pair of body names.

## Project layout

```
vectorjoint/
  stepio.py     STEP import with body names (XCAF)
  plates.py     plate recognition
  joints.py     butt extension, overlap analysis, classification, finger layout, cuts
  flatten.py    mid-plane section -> loops of lines and true arcs, kerf offset
  layout.py     orientation, MaxRects nesting, label placement
  export.py     DXF (ezdxf) and SVG writers
  pipeline.py   staged pipeline with caching (layout changes don't redo the 3D work)
  project.py    .vectorjoint project files (linked STEP, settings, output path)
  cli.py        command line + watch mode
  app/          PySide6 app: OpenGL 3D view, sheet view, tables, settings;
                system.py: what differs between macOS, Windows and Linux
tests/          sample models (also in examples/) and end-to-end validity tests
packaging/      PyInstaller spec, build scripts for macOS, Windows and Linux, app icon (AppIcon.iconset),
                Windows installer (windows/), Linux desktop entry and AppImage files (linux/)
docs/brand/     logo kit: marks, lockups, app icon master, colours
```

Run the tests with `python -m pytest tests` (set `QT_QPA_PLATFORM=offscreen` without a
display). GitHub runs them on Linux and Windows whenever the code changes (**Actions ▸ Tests**).

Continuing development? Start with the **[developer guide](docs/DEVELOPMENT.md)**:
how the joint engine works, what has been verified, known quirks and open ideas.

## Feedback

Found a bug, a joint that comes out wrong, or something confusing? Open an
[issue](../../issues/new/choose); screenshots help a lot. **Don't attach your own
STEP files to an issue:** issues are public, and STEP files contain your
computer's user name and folder paths. Say in the issue that the problem needs
your model, and we'll find a private way to share it.

## License

VectorJoint is open source under the [MIT license](LICENSE). The name, logo and
app icon are not covered by it. The downloadable app includes Qt, Open CASCADE
and other libraries under their own licenses: see
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
