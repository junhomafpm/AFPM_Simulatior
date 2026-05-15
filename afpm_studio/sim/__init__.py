"""Real-time physics simulation engine.

Step-1.7 contents:

* :class:`AnalyticalAFPM` -- closed-form AFPM torque source. Promoted
  from a pytest fixture to a runtime module because the live engine
  uses it as the torque plant until Step 5's Maxwell-stress FEM lands.
* :class:`RotorMechanical` -- single-DOF rigid-body rotor dynamics,
  :math:`J\\dot\\omega = T_{em} - T_{load} - B_{visc}\\,\\omega`.
* :class:`PhysicsEngine` -- a QObject that owns
  (:math:`\\theta_m, \\omega, i_q`) state, glues the FOC torque loop
  to the torque plant and the mechanical integrator, and emits a
  :sig:`state_changed` signal at the UI tick rate.

Step 8 will move :class:`PhysicsEngine` onto a dedicated QThread and
replace :class:`AnalyticalAFPM` with the FEM-derived torque source.
"""

from __future__ import annotations

from .engine import PhysicsEngine
from .mechanical import RotorMechanical
from .torque_model import AnalyticalAFPM

__all__ = ["AnalyticalAFPM", "PhysicsEngine", "RotorMechanical"]
