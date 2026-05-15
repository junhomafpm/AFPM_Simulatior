"""Physical and numerical constants used across AFPM-Studio.

All quantities are stored in SI units internally. UI conversion happens in
:mod:`afpm_studio.units`.

References
----------
.. [Pyr] J. Pyrhonen, T. Jokinen, V. Hrabovcova, *Design of Rotating Electrical
   Machines*, 2nd ed., Wiley, 2014.
.. [CODATA] CODATA 2018 recommended values.
"""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Universal constants (CODATA 2018)
# ---------------------------------------------------------------------------
MU_0: Final[float] = 1.25663706212e-6  # Vacuum permeability [H/m]
EPS_0: Final[float] = 8.8541878128e-12  # Vacuum permittivity [F/m]
ELEMENTARY_CHARGE: Final[float] = 1.602176634e-19  # [C]
BOLTZMANN: Final[float] = 1.380649e-23  # [J/K]
ABS_ZERO_CELSIUS: Final[float] = -273.15  # [degC]

# ---------------------------------------------------------------------------
# Conductor properties at 20 degC (handbook values)
# ---------------------------------------------------------------------------
RHO_CU_20C: Final[float] = 1.724e-8  # Copper resistivity at 20 degC [Ohm*m]
ALPHA_CU: Final[float] = 3.93e-3  # Copper temperature coefficient [1/K]
RHO_AL_20C: Final[float] = 2.82e-8  # Aluminium resistivity [Ohm*m]
ALPHA_AL: Final[float] = 4.03e-3  # Aluminium temperature coefficient [1/K]

# ---------------------------------------------------------------------------
# Default numerical tolerances
# ---------------------------------------------------------------------------
NEWTON_TOL: Final[float] = 1.0e-6
NEWTON_MAX_ITER: Final[int] = 50
CG_TOL: Final[float] = 1.0e-9
CG_MAX_ITER: Final[int] = 2000

# ---------------------------------------------------------------------------
# Default real-time loop timing (seconds)
# ---------------------------------------------------------------------------
DT_INVERTER: Final[float] = 1.0e-5
DT_EM_CIRCUIT: Final[float] = 1.0e-4
DT_THERMAL: Final[float] = 1.0e-2
UI_TARGET_FPS: Final[int] = 60
SCOPE_BUFFER_SAMPLES: Final[int] = 200_000

# ---------------------------------------------------------------------------
# Default mesh sizing knobs
# ---------------------------------------------------------------------------
DEFAULT_AIRGAP_LAYERS: Final[int] = 4
DEFAULT_SLOT_BEZIER_HANDLES: Final[int] = 8

# ---------------------------------------------------------------------------
# Validation tolerances (PROMPT.md sections A-E)
# ---------------------------------------------------------------------------
VALIDATION_TOL = {
    "A_airgap_pm_rms": 0.01,         # 1 % vs magpylib
    "B_backemf_peak": 0.03,           # 3 % vs Aydin 2004
    "B_backemf_thd": 0.05,            # 5 % vs Aydin 2004
    "C_torque_angle": 0.04,           # 4 % vs Woolmer 2007
    "D_thermal_steady_K": 2.0,        # 2 K vs Mellor 1991
    "D_thermal_tau": 0.10,            # 10 % time-constant
    "E_femm_2d": 0.05,                # 5 % vs FEMM 4.2
}
