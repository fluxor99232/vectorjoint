"""Thin helpers over OCP (OpenCascade) that hide API differences between
OCCT 7.x (static methods end in ``_s``) and OCCT 8.x builds."""
from __future__ import annotations

import math
from typing import Iterable, Iterator

from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
from OCP.Bnd import Bnd_Box
from OCP.GeomAbs import GeomAbs_Plane
from OCP.GProp import GProp_GProps
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID, TopAbs_WIRE, TopAbs_REVERSED, TopAbs_IN, TopAbs_ON
from OCP.TopExp import TopExp_Explorer
try:  # OCCT 7.x
    from OCP.TopTools import TopTools_ListOfShape
except ImportError:  # OCCT 8.x
    from OCP.collections import List_TopoDS_Shape as TopTools_ListOfShape
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec, gp_Ax3

import numpy as np

TOL = 1e-6


def _static(cls, name):
    f = getattr(cls, name + "_s", None)
    return f if f is not None else getattr(cls, name)


_to_face = _static(TopoDS, "Face")
_to_edge = _static(TopoDS, "Edge")
_to_solid = _static(TopoDS, "Solid")
_to_wire = _static(TopoDS, "Wire")
_vol_props = _static(BRepGProp, "VolumeProperties")
_surf_props = _static(BRepGProp, "SurfaceProperties")
_bnd_add = _static(BRepBndLib, "Add")


def to_face(s):
    return _to_face(s)


def to_edge(s):
    return _to_edge(s)


def to_wire(s):
    return _to_wire(s)


def to_solid(s):
    return _to_solid(s)


def explore(shape: TopoDS_Shape, kind) -> Iterator[TopoDS_Shape]:
    cast = {TopAbs_FACE: _to_face, TopAbs_EDGE: _to_edge, TopAbs_SOLID: _to_solid, TopAbs_WIRE: _to_wire}[kind]
    exp = TopExp_Explorer(shape, kind)
    while exp.More():
        yield cast(exp.Current())
        exp.Next()


def faces(shape):
    return list(explore(shape, TopAbs_FACE))


def solids(shape):
    return list(explore(shape, TopAbs_SOLID))


def edges(shape):
    return list(explore(shape, TopAbs_EDGE))


def volume(shape) -> float:
    if shape is None or shape.IsNull():
        return 0.0
    p = GProp_GProps()
    _vol_props(shape, p)
    return abs(p.Mass())


def area(face) -> float:
    p = GProp_GProps()
    _surf_props(face, p)
    return p.Mass()


def centroid(shape) -> np.ndarray:
    p = GProp_GProps()
    _vol_props(shape, p)
    c = p.CentreOfMass()
    return np.array([c.X(), c.Y(), c.Z()])


def face_centroid(face) -> np.ndarray:
    p = GProp_GProps()
    _surf_props(face, p)
    c = p.CentreOfMass()
    return np.array([c.X(), c.Y(), c.Z()])


def bbox(shape) -> tuple[np.ndarray, np.ndarray]:
    b = Bnd_Box()
    _bnd_add(shape, b, True)
    lo, hi = b.CornerMin(), b.CornerMax()
    x0, y0, z0, x1, y1, z1 = lo.X(), lo.Y(), lo.Z(), hi.X(), hi.Y(), hi.Z()
    return np.array([x0, y0, z0]), np.array([x1, y1, z1])


def bbox_overlap(a, b, tol=1e-3) -> bool:
    a0, a1 = a
    b0, b1 = b
    return bool(np.all(a0 <= b1 + tol) and np.all(b0 <= a1 + tol))


def plane_of(face):
    """Return (origin, outward normal) of a planar face, or None."""
    s = BRepAdaptor_Surface(face)
    if s.GetType() != GeomAbs_Plane:
        return None
    pl = s.Plane()
    ax = pl.Axis()
    n = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
    o = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
    if face.Orientation() == TopAbs_REVERSED:
        n = -n
    return o, n


def pnt(v) -> gp_Pnt:
    return gp_Pnt(float(v[0]), float(v[1]), float(v[2]))


def vdir(v) -> gp_Dir:
    return gp_Dir(float(v[0]), float(v[1]), float(v[2]))


def common(a, b):
    op = BRepAlgoAPI_Common(a, b)
    op.SetFuzzyValue(1e-5)
    op.Build()
    return op.Shape()


def _list(shapes: Iterable[TopoDS_Shape]) -> TopTools_ListOfShape:
    lst = TopTools_ListOfShape()
    for s in shapes:
        lst.Append(s)
    return lst


def cut_many(shape, tools: list):
    if not tools:
        return shape
    op = BRepAlgoAPI_Cut()
    op.SetArguments(_list([shape]))
    op.SetTools(_list(tools))
    op.SetFuzzyValue(1e-5)
    op.SetRunParallel(True)
    op.SetUseOBB(True)
    op.Build()
    if not op.IsDone():
        raise RuntimeError("boolean cut failed")
    return op.Shape()


def fuse_many(shapes: list):
    if len(shapes) == 1:
        return shapes[0]
    op = BRepAlgoAPI_Fuse()
    op.SetArguments(_list(shapes[:1]))
    op.SetTools(_list(shapes[1:]))
    op.SetFuzzyValue(1e-5)
    op.Build()
    if not op.IsDone():
        raise RuntimeError("boolean fuse failed")
    return op.Shape()


def unify(shape):
    u = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    u.Build()
    return u.Shape()


def largest_solid(shape):
    ss = solids(shape)
    if not ss:
        return shape
    return max(ss, key=volume)


def compound(shapes):
    b = BRep_Builder()
    c = TopoDS_Compound()
    b.MakeCompound(c)
    for s in shapes:
        b.Add(c, s)
    return c


def oriented_box(origin, xdir, zdir, dx, dy, dz):
    """Box with its corner at origin, local X=xdir, Z=zdir."""
    ax = gp_Ax2(pnt(origin), vdir(zdir), vdir(xdir))
    return BRepPrimAPI_MakeBox(ax, float(dx), float(dy), float(dz)).Shape()


def prism(face, vec):
    return BRepPrimAPI_MakePrism(face, gp_Vec(float(vec[0]), float(vec[1]), float(vec[2]))).Shape()


def point_in_solid(shape, p, tol=1e-4) -> bool:
    c = BRepClass3d_SolidClassifier(shape, pnt(p), tol)
    return c.State() == TopAbs_IN


def point_in_or_on(shape, p, tol=1e-4) -> bool:
    c = BRepClass3d_SolidClassifier(shape, pnt(p), tol)
    return c.State() in (TopAbs_IN, TopAbs_ON)


def transform(shape, trsf: gp_Trsf):
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def translate(shape, v):
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(float(v[0]), float(v[1]), float(v[2])))
    return transform(shape, t)


def frame_trsf(origin, xdir, ydir, zdir) -> gp_Trsf:
    """Transform that maps the given world frame onto the global XY frame."""
    t = gp_Trsf()
    t.SetTransformation(gp_Ax3(pnt(origin), vdir(zdir), vdir(xdir)))
    return t


def curve_points(edge, deflection=0.05):
    """Ordered (respecting edge orientation) sample points along an edge."""
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    c = BRepAdaptor_Curve(edge)
    d = GCPnts_QuasiUniformDeflection(c, deflection)
    pts = []
    if d.IsDone():
        for i in range(1, d.NbPoints() + 1):
            p = d.Value(i)
            pts.append((p.X(), p.Y(), p.Z()))
    else:
        f, l = c.FirstParameter(), c.LastParameter()
        for i in range(33):
            p = c.Value(f + (l - f) * i / 32)
            pts.append((p.X(), p.Y(), p.Z()))
    if edge.Orientation() == TopAbs_REVERSED:
        pts.reverse()
    return pts


def unit(v):
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def angle_deg(a, b):
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(unit(a), unit(b)))))))


def quiet():
    """Silence OpenCascade's console chatter (STEP statistics etc.)."""
    try:
        from OCP.Message import Message
        m = _static(Message, "DefaultMessenger")()
        printers = m.Printers()
        for _ in range(printers.Length() if hasattr(printers, "Length") else printers.Size()):
            m.RemovePrinter(printers.First())
            printers = m.Printers()
    except Exception:
        pass


quiet()
