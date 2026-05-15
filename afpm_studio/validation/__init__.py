"""Validation suite (Step 10).

Five benchmark cases, each with a published reference dataset under
``data/benchmarks/``:

A. Single-PM airgap flux vs :mod:`magpylib` analytical (tol 1 % RMS).
B. TORUS open-circuit back-EMF vs Aydin et al., 2004 (3 % peak, 5 % THD).
C. YASA-15 locked-rotor torque-angle vs Woolmer 2007 (4 % at every 5 deg).
D. Thermal step response vs Mellor 1991 (2 K steady-state, 10 % tau).
E. 2D slice vs FEMM 4.2 export through :mod:`pyfemm` on Windows (5 %).

The suite is invoked from the Simulation menu and from ``pytest -m validation``.
"""

from __future__ import annotations

__all__: list[str] = []
