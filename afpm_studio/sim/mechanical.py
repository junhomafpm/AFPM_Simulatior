"""Rigid-body rotor mechanics.

Single rotational degree of freedom:

.. math::
    J\\,\\dot\\omega = T_{em} - T_{load} - B_{visc}\\,\\omega

with state :math:`(\\theta_m, \\omega)`. Integration lives in the
caller (:class:`afpm_studio.sim.PhysicsEngine`); this dataclass only
exposes the parameter set and the right-hand side.

References
----------
.. [Pyr14] Pyrhonen et al., *Design of Rotating Electrical Machines*,
   2014, sec. 1.6 (mechanical model).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RotorMechanical:
    """Inertia + viscous friction + constant load torque."""

    J: float = 0.01       # kg.m^2 -- rotor + reduced load inertia
    B_visc: float = 0.02  # N.m.s -- viscous damping
    T_load: float = 0.0   # N.m -- external load torque (constant for now)

    def domega_dt(self, T_em: float, omega: float) -> float:
        """Right-hand side of the angular-momentum equation [rad/s^2]."""
        if self.J <= 0.0:
            raise ValueError("Rotor inertia J must be positive.")
        return (T_em - self.T_load - self.B_visc * omega) / self.J
