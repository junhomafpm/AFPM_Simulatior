"""Low-level mesh primitives shared by the topology builders.

The annular-sector builder constructs closed solid quads directly rather
than relying on VTK's polygon triangulator, which is fan-only and can
emit degenerate triangles for non-convex annular shapes.
"""

from __future__ import annotations

import math

import numpy as np
import pyvista as pv

_TWO_PI = 2.0 * math.pi


def annular_sector(
    r_in: float,
    r_out: float,
    t0: float,
    t1: float,
    z0: float,
    z1: float,
    n_arc: int = 28,
) -> pv.PolyData:
    """Closed solid annular sector between two radii / angles / heights.

    Returns a :class:`pyvista.PolyData` with explicit quad faces for both
    end-caps, the outer and inner side walls, and the two radial side
    walls. Robust for non-convex annular shapes.
    """
    n = n_arc + 1
    thetas = np.linspace(t0, t1, n)
    cos_t, sin_t = np.cos(thetas), np.sin(thetas)

    pts = np.zeros((4 * n, 3), dtype=float)
    pts[0:n, 0] = r_out * cos_t
    pts[0:n, 1] = r_out * sin_t
    pts[0:n, 2] = z0
    pts[n:2 * n, 0] = r_in * cos_t
    pts[n:2 * n, 1] = r_in * sin_t
    pts[n:2 * n, 2] = z0
    pts[2 * n:3 * n, 0] = r_out * cos_t
    pts[2 * n:3 * n, 1] = r_out * sin_t
    pts[2 * n:3 * n, 2] = z1
    pts[3 * n:4 * n, 0] = r_in * cos_t
    pts[3 * n:4 * n, 1] = r_in * sin_t
    pts[3 * n:4 * n, 2] = z1

    faces: list[int] = []
    for i in range(n - 1):
        faces.extend([4, i + 1, i, n + i, n + i + 1])                       # bottom (-z)
        faces.extend([4, 2 * n + i, 2 * n + i + 1, 3 * n + i + 1, 3 * n + i])  # top (+z)
        faces.extend([4, i, i + 1, 2 * n + i + 1, 2 * n + i])               # outer wall
        faces.extend([4, n + i + 1, n + i, 3 * n + i, 3 * n + i + 1])       # inner wall
    faces.extend([4, 0, 2 * n, 3 * n, n])                                    # radial end @ t0
    faces.extend([4, n - 1, 2 * n - 1, 4 * n - 1, 3 * n - 1])                # radial end @ t1

    return pv.PolyData(pts, faces=np.array(faces, dtype=np.int64))


def disc_annulus(
    r_in: float,
    r_out: float,
    z0: float,
    z1: float,
    n_arc: int = 96,
) -> pv.PolyData:
    """Full 2*pi annular ring (back yoke, rotor back iron, etc.)."""
    return annular_sector(r_in, r_out, 0.0, _TWO_PI, z0, z1, n_arc)


def axial_cylinder(
    radius: float,
    z_lo: float,
    z_hi: float,
    resolution: int = 48,
) -> pv.PolyData:
    """Solid right-circular cylinder along the z-axis."""
    height = z_hi - z_lo
    center_z = 0.5 * (z_hi + z_lo)
    return pv.Cylinder(
        center=(0.0, 0.0, center_z),
        direction=(0.0, 0.0, 1.0),
        radius=radius,
        height=height,
        resolution=resolution,
    )
