"""Finite-element solvers.

Planned modules:

* ``axisymmetric.py`` (Step 4) - 2D axisymmetric magnetostatic solver in
  (r, z) using :mod:`scikit-fem`. Governing eqn (Pyrhonen 2014, eq. 2.137)::

      nabla x (nu nabla x A_phi) = J_phi - sigma dA_phi/dt + nabla x (nu B_r)

  Nonlinear (B-H) Newton-Raphson with line search. Cached LU factor for the
  linearised system between sweep angles.

* ``stitching.py`` (Step 5) - 2.5D azimuthal slot stitching via Maxwell
  stress tensor on a cylindrical surface inside the airgap; cross-validated
  with Arkkio's volumetric method.

* ``flux_lut.py`` (Step 6) - flux-linkage lookup tables lambda_d(i_d, i_q),
  lambda_q(i_d, i_q) extracted from the FEM and consumed by the dq circuit.
"""

from __future__ import annotations

from .airgap_solver import (
    AirgapFieldResult,
    RZFluxGrid,
    ThetaZFluxGrid,
    airgap_field_profile,
    coil_current_sources,
    compute_rz_flux_grid,
    compute_thetaz_flux_grid,
    lambda_pm_from_fem,
    peak_airgap_Bz,
)

__all__ = [
    "AirgapFieldResult",
    "RZFluxGrid",
    "ThetaZFluxGrid",
    "airgap_field_profile",
    "coil_current_sources",
    "compute_rz_flux_grid",
    "compute_thetaz_flux_grid",
    "lambda_pm_from_fem",
    "peak_airgap_Bz",
]
