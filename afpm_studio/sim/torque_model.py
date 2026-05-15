"""Closed-form AFPM torque source (runtime module).

.. math::
    T_e(i_q, \\theta_e, \\theta_m)
        = K_t i_q
        + K_t i_q \\big[a_6 \\cos(6\\theta_e) + a_{12}\\cos(12\\theta_e)\\big]
        + T_{cog}\\sin(N_c \\theta_m)

where :math:`K_t = \\tfrac{3}{2} p \\lambda_{PM}` is the linearised
torque constant and :math:`N_c = \\mathrm{lcm}(Q_s, 2p)` is the
dominant cogging order. The :math:`a_h` factors model rotor-MMF /
slotting interaction harmonics [Pyr14]_.

This is **not** an FEM solver -- Step 5 (2.5D Maxwell stress) replaces
it as the torque source for :class:`afpm_studio.sim.PhysicsEngine`.
Until then, it gives the engine a controllable, repeatable plant.

References
----------
.. [Pyr14] J. Pyrhonen, T. Jokinen, V. Hrabovcova, *Design of Rotating
   Electrical Machines*, 2nd ed., Wiley, 2014, ch. 7.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class AnalyticalAFPM:
    """Closed-form AFPM torque source. See module docstring for symbols."""

    p: int = 8
    lambda_pm: float = 0.08
    h6_ratio: float = 0.04
    h12_ratio: float = 0.015
    T_cog_amp: float = 0.05
    N_lcm: int = 48

    @property
    def Kt(self) -> float:
        """Linearised torque-per-amp :math:`K_t = \\tfrac{3}{2} p \\lambda_{PM}`."""
        return 1.5 * self.p * self.lambda_pm

    def torque(self, iq: float, theta_e: float, theta_m: float) -> float:
        """Instantaneous electromagnetic torque at the operating point."""
        T_main = self.Kt * iq
        T_h = T_main * (
            self.h6_ratio * math.cos(6.0 * theta_e)
            + self.h12_ratio * math.cos(12.0 * theta_e)
        )
        T_cog = self.T_cog_amp * math.sin(self.N_lcm * theta_m)
        return T_main + T_h + T_cog
