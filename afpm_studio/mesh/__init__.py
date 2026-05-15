"""Mesh generation and incremental remeshing.

Planned wrappers around :mod:`pygmsh` / :mod:`gmsh` for:

* 2.5D axisymmetric slice with airgap interface band (Step 5).
* Slot-local re-mesh that preserves global node IDs for FEM matrix caching
  (Step 3).
* Quality control: aspect ratio, skewness, Jacobian positivity gates.
"""

from __future__ import annotations

__all__: list[str] = []
