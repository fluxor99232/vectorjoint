"""STEP import (keeping body / component names) and export."""
from __future__ import annotations

from dataclasses import dataclass

from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
try:  # OCCT 7.x
    from OCP.TDF import TDF_LabelSequence
except ImportError:  # OCCT 8.x
    from OCP.collections import Sequence_TDF_Label as TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_DocumentTool

from .occ import _static, solids

_shape_tool = _static(XCAFDoc_DocumentTool, "ShapeTool")
_name_id = _static(TDataStd_Name, "GetID")


import locale
import os
import re
import shutil
import sys
import tempfile

GENERIC = re.compile(r"^\s*(body|solid|part|root|component|brep|shape|open\s*cascade.*|unnamed)?\s*[#(]?\d*[)]?"
                     r"(\s*\(\d+\))?\s*$", re.I)   # also copies, "Body 01 (1)"


def is_generic(name: str) -> bool:
    """Names CAD tools make up ("Body 01", "root", "Solid1") rather than the user."""
    return not name or bool(GENERIC.match(name))


@dataclass
class NamedSolid:
    name: str
    shape: object  # TopoDS_Solid in world coordinates
    generic: bool = False   # True: name it from its position instead


def _label_name(label) -> str:
    attr = TDataStd_Name()
    if label.FindAttribute(_name_id(), attr):
        s = attr.Get()
        try:
            return s.ToExtString()
        except Exception:  # pragma: no cover - binding differences
            return str(s)
    return ""


def read_step(path: str) -> list[NamedSolid]:
    """Read every solid in a STEP file, with the most specific name available."""
    _c_numeric()
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except PermissionError as e:
        if sys.platform == "darwin":
            raise IOError(
                f"macOS did not allow VectorJoint to read this file ({e.strerror}). Open System Settings > "
                "Privacy & Security > Files and Folders and allow VectorJoint access to that folder, "
                "or move the file to another folder.") from e
        raise IOError(f"VectorJoint isn't allowed to read this file ({e.strerror}). Check its "
                      "permissions, or copy it to a folder of your own.") from e
    except OSError as e:
        raise IOError(f"Could not open the file: {e.strerror or e}") from e
    data = _plain_step(raw)
    if data is None:
        raise IOError("This is not a STEP file (its header is missing).\n"
                      f"Size: {len(raw)} bytes. It starts with: {raw[:48]!r}")
    if data is not raw:
        # compressed / re-encoded: hand the kernel a plain copy
        tmpdir = tempfile.mkdtemp(prefix="vectorjoint-")
        try:
            plain = os.path.join(tmpdir, "design.step")
            with open(plain, "wb") as f:
                f.write(data)
            return _read_any(plain)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    return _read_any(path)


def _plain_step(raw: bytes):
    """The file as plain STEP text: unpacks gzip / zip (.stpz) and UTF-16 / UTF-8-BOM
    variants. Returns raw itself when it already is plain, None if it isn't STEP."""
    import gzip
    import io
    import zipfile
    if raw[:2] == b"\x1f\x8b":
        try:
            return _plain_step(gzip.decompress(raw)) or None
        except OSError:
            return None
    if raw[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for n in z.namelist():
                    if n.lower().endswith((".step", ".stp")) or len(z.namelist()) == 1:
                        got = _plain_step(z.read(n))
                        if got is not None:
                            return got
        except zipfile.BadZipFile:
            return None
        return None
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return _plain_step(raw.decode("utf-16").encode("utf-8"))
        except UnicodeError:
            return None
    if raw[:3] == b"\xef\xbb\xbf":
        return _plain_step(raw[3:])
    if b"ISO-10303-21" in raw[:4096]:
        return raw
    return None


def _read_any(path: str) -> list[NamedSolid]:
    errors = []
    for attempt in (_read_xcaf, _read_plain):
        try:
            return attempt(path)
        except Exception as e:
            errors.append(f"{attempt.__name__[1:]}: {e}")
    # The geometry kernel can trip over some file paths: read a plain copy instead.
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "design.step")
        shutil.copyfile(path, copy)
        for attempt in (_read_xcaf, _read_plain):
            try:
                return attempt(copy)
            except Exception as e:
                errors.append(f"{attempt.__name__[1:]} (copy): {e}")
    raise IOError("The STEP reader rejected this file.\n"
                  f"Number format: {locale.setlocale(locale.LC_NUMERIC)}\n" + "\n".join(errors))


def _c_numeric():
    """STEP numbers use a decimal point. Qt switches the process to the system locale
    (e.g. German, with decimal commas), which can make C number parsing fail."""
    try:
        locale.setlocale(locale.LC_NUMERIC, "C")
    except locale.Error:  # pragma: no cover
        pass


def _read_plain(path):
    r = STEPControl_Reader()
    if r.ReadFile(path) != IFSelect_RetDone:
        raise IOError(f"Could not read STEP file: {path}")
    r.TransferRoots()
    shape = r.OneShape()
    return [NamedSolid("Part", s, generic=True) for s in solids(shape)]


def _read_xcaf(path):
    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    r.SetColorMode(False)
    r.SetLayerMode(False)
    if r.ReadFile(path) != IFSelect_RetDone:
        raise IOError(f"Could not read STEP file: {path}")
    if not r.Transfer(doc):
        raise IOError("STEP transfer failed")
    st = _shape_tool(doc.Main())
    try:
        treader = r.Reader().WS().TransferReader()
    except Exception:  # pragma: no cover
        treader = None

    def solid_name(solid) -> str:
        """Name stored on the STEP solid itself (many CAD programs put body names here)."""
        if treader is None:
            return ""
        try:
            ent = treader.EntityFromShapeResult(solid, 1)
            if ent is not None and hasattr(ent, "Name") and ent.Name() is not None:
                return ent.Name().ToCString().strip()
        except Exception:
            pass
        return ""

    get_shape = _static(type(st), "GetShape")
    is_assembly = _static(type(st), "IsAssembly")
    get_components = _static(type(st), "GetComponents")
    is_reference = _static(type(st), "IsReference")
    get_referred = _static(type(st), "GetReferredShape")
    get_location = _static(type(st), "GetLocation")

    out: list[NamedSolid] = []

    def walk(label, loc: TopLoc_Location, inherited: str):
        name = _label_name(label) or inherited
        if is_reference(label):
            ref = TDF_Label()
            get_referred(label, ref)
            # instance name wins if it is meaningful, else the product name
            ref_name = _label_name(ref)
            inst = _label_name(label)
            nm = inst if inst and not inst.startswith("=>") else (ref_name or inherited)
            walk(ref, loc.Multiplied(get_location(label)), nm)
            return
        if is_assembly(label):
            comps = TDF_LabelSequence()
            get_components(label, comps, False)
            for i in range(1, comps.Length() + 1):
                walk(comps.Value(i), loc, name)
            return
        shape = get_shape(label)
        if shape.IsNull():
            return
        for s in solids(shape):
            own = solid_name(s)
            nm = own if not is_generic(own) else (name if not is_generic(name) else "")
            out.append(NamedSolid(nm or "Part", s.Moved(loc), generic=not nm))

    free = TDF_LabelSequence()
    st.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        walk(free.Value(i), TopLoc_Location(), "")

    if not out:
        return _read_plain(path)
    uniquify(out)
    return out


def uniquify(items):
    """Make names unique: 'Side', 'Side' -> 'Side 1', 'Side 2'."""
    counts: dict[str, int] = {}
    for it in items:
        counts[it.name] = counts.get(it.name, 0) + 1
    seen: dict[str, int] = {}
    for it in items:
        if counts[it.name] > 1:
            seen[it.name] = seen.get(it.name, 0) + 1
            it.name = f"{it.name} {seen[it.name]}"


def write_step(parts: list[tuple[str, object]], path: str):
    """Write named shapes as separate products (used by tests and 'export 3D')."""
    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    st = _shape_tool(doc.Main())
    set_name = _static(TDataStd_Name, "Set")
    for name, shape in parts:
        lab = st.AddShape(shape, False)
        set_name(lab, TCollection_ExtendedString(name))
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.Transfer(doc, STEPControl_AsIs)
    if w.Write(path) != IFSelect_RetDone:
        raise IOError(f"Could not write {path}")
