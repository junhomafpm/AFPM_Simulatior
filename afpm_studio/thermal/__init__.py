"""Thermal solvers (Step 7).

Planned modules:

* ``lptn.py`` - 17-node Lumped Parameter Thermal Network auto-generated
  from geometry, with user-extensible nodes. References Mellor, Roberts &
  Turner, 1991.
* ``thermal_fem.py`` - optional 2D/3D FEM thermal solver on the same mesh
  as the magnetic problem (slower; off by default).
* ``coupling.py`` - bidirectional EM <-> thermal coupling: loss map drives
  Q_dot; T updates rho_cu(T) and B_r(T), closing the loop at 100 Hz.
"""

from __future__ import annotations

__all__: list[str] = []
