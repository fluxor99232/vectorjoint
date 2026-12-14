"""Tessellation of shapes for the 3D preview."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location

from .occ import _static, curve_points, edges, faces

_triangulation = _static(BRep_Tool, "Triangulation")


@dataclass
class Mesh:
    tris: np.ndarray      # (M, 3, 3) float32 triangle corners
    normals: np.ndarray   # (M, 3) float32 flat normals
    lines: np.ndarray     # (K, 2, 3) float32 edge segments

    @property
    def bounds(self):
        if len(self.tris) == 0:
            return np.zeros(3), np.zeros(3)
        p = self.tris.reshape(-1, 3)
        return p.min(axis=0), p.max(axis=0)


def tessellate(shape, deflection=0.1, angular=0.3) -> Mesh:
    BRepMesh_IncrementalMesh(shape, deflection, False, angular, True)
    tris = []
    for f in faces(shape):
        loc = TopLoc_Location()
        tri = _triangulation(f, loc)
        if tri is None:
            continue
        trsf = loc.Transformation()
        nodes = np.array([[(p := tri.Node(i).Transformed(trsf)).X(), p.Y(), p.Z()]
                          for i in range(1, tri.NbNodes() + 1)])
        idx = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1
        if f.Orientation() == TopAbs_REVERSED:
            idx = idx[:, ::-1]
        tris.append(nodes[idx])
    if tris:
        t = np.concatenate(tris).astype(np.float32)
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.where(ln == 0, 1, ln)
    else:
        t = np.zeros((0, 3, 3), np.float32)
        n = np.zeros((0, 3), np.float32)
    segs = []
    for e in edges(shape):
        pts = curve_points(e, deflection)
        for a, b in zip(pts, pts[1:]):
            segs.append((a, b))
    lines = np.array(segs, dtype=np.float32) if segs else np.zeros((0, 2, 3), np.float32)
    return Mesh(t, n.astype(np.float32), lines)


def ray_hits(mesh: Mesh, origin, direction):
    """Distance along the ray to the nearest triangle, or None (Moller-Trumbore)."""
    if len(mesh.tris) == 0:
        return None
    v0, v1, v2 = mesh.tris[:, 0], mesh.tris[:, 1], mesh.tris[:, 2]
    e1, e2 = v1 - v0, v2 - v0
    p = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
    tv = origin - v0
    u = np.einsum("ij,ij->i", tv, p) * inv
    q = np.cross(tv, e1)
    v = (q @ direction) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0)
    if not hit.any():
        return None
    return float(t[hit].min())


def cylinders(centres, axis, r: float, z0: float, z1: float, seg: int = 20) -> Mesh:
    """Mesh of upright cylinders (screw holes in the 3D preview): ``centres``
    on the axis at z = 0, the cylinders running from z0 to z1 along ``axis``."""
    axis = np.asarray(axis, float)
    axis = axis / np.linalg.norm(axis)
    ref = np.array([1.0, 0, 0]) if abs(axis[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(axis, ref)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    ring = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v          # (seg, 3)
    tris, nrms, lines = [], [], []
    for c in centres:
        c = np.asarray(c, float)
        b, t = c + axis * z0, c + axis * z1
        pb, pt = b + r * ring, t + r * ring
        for k in range(seg):
            k2 = (k + 1) % seg
            n = ring[k] + ring[k2]
            n /= np.linalg.norm(n)
            tris += [(pb[k], pb[k2], pt[k2]), (pb[k], pt[k2], pt[k]), (t, pt[k], pt[k2]), (b, pb[k2], pb[k])]
            nrms += [n, n, axis, -axis]
            lines += [(pt[k], pt[k2]), (pb[k], pb[k2])]
    if not tris:
        return Mesh(np.zeros((0, 3, 3), np.float32), np.zeros((0, 3), np.float32), np.zeros((0, 2, 3), np.float32))
    return Mesh(np.asarray(tris, np.float32), np.asarray(nrms, np.float32), np.asarray(lines, np.float32))
