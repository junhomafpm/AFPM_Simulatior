"""Parametric AFPM geometry builders.

Public surface:

* :class:`AFPMConfig` -- frozen dataclass describing one machine.
* :class:`Topology` -- enum of selectable topologies.
* :class:`GeometryBundle` -- builder output (named meshes + rotor list).
* :func:`build_geometry` -- dispatches on :attr:`AFPMConfig.topology` to
  the correct topology builder.
* :data:`COLORS` -- per-mesh-name RGB table used by the viewport.
* :mod:`afpm_studio.geometry.primitives` -- low-level mesh helpers
  (annular_sector, disc_annulus, axial_cylinder).

Step 3 will add Bezier slot profiles + incremental remesh; Step 4 will
add the FEM-grade mesh needed by the magnetostatic solver. Those
additions are designed to plug into the same :class:`GeometryBundle`
interface so the viewport and engine consumers stay unchanged.
"""

from __future__ import annotations

from .builders import (
    COLORS,
    GeometryBundle,
    build_coreless,
    build_geometry,
    build_sssr,
    build_torus_nn,
    build_torus_ns,
    build_yasa,
)
from .config import AFPMConfig, Topology, WindingPattern, WireType

__all__ = [
    "AFPMConfig",
    "COLORS",
    "GeometryBundle",
    "Topology",
    "WindingPattern",
    "WireType",
    "build_coreless",
    "build_geometry",
    "build_sssr",
    "build_torus_nn",
    "build_torus_ns",
    "build_yasa",
]
