"""Closed-form AFPM torque model -- pytest fixture only.

Generates a synthetic instantaneous electromagnetic torque

.. math::
    T_e(\\theta_e, \\theta_m, i_q) =
        \\tfrac{3}{2}\\, p\\, \\lambda_{PM}\\, i_q
        \\left[\\,1 + a_6 \\cos(6\\theta_e + \\varphi_6)
                 + a_{12}\\cos(12\\theta_e + \\varphi_{12})\\,\\right]
        + T_{\\mathrm{cog}}\\sin(N_c \\theta_m)

where :math:`a_h` model the rotor-MMF / slotting interaction harmonics
[Pyr14]_ and :math:`N_c = \\mathrm{lcm}(Q_s, 2p)` is the dominant cogging
order.

This is **not** an FEM solver. Its only purpose is to give the harmonic
ripple compensator a controllable, repeatable plant to be exercised by
pytest before Steps 4-6 land.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(slots=True)
class AnalyticalAFPM:
    """Minimal closed-form AFPM torque source. See module docstring for symbols."""

    p_pairs: int = 8
    lambda_pm: float = 0.08
    a6: float = 0.05
    a12: float = 0.02
    phi6: float = 0.0
    phi12: float = 0.0
    T_cog_amp: float = 0.0
    N_cog: int = 48

    def mean_torque_per_amp(self) -> float:
        """:math:`K_t = \\tfrac{3}{2} p \\lambda_{PM}` -- the linearised constant."""
        return 1.5 * self.p_pairs * self.lambda_pm

    def torque(self, theta_e: float, theta_m: float, i_q: float) -> float:
        """Instantaneous electromagnetic torque at the operating point."""
        kt = self.mean_torque_per_amp()
        ripple = (
            1.0
            + self.a6 * math.cos(6.0 * theta_e + self.phi6)
            + self.a12 * math.cos(12.0 * theta_e + self.phi12)
        )
        t_em = kt * i_q * ripple
        t_cog = self.T_cog_amp * math.sin(self.N_cog * theta_m)
        return t_em + t_cog


def iq_for_torque(model: AnalyticalAFPM, t_ref: float) -> float:
    """Solve the mean torque-per-amp equation for :math:`i_q^*`."""
    return t_ref / model.mean_torque_per_amp()
