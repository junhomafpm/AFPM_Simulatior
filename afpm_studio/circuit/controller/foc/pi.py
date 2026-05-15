"""Discrete proportional-integral controller with selectable anti-windup.

Two anti-windup schemes are supported:

``"backcalc"`` (default)
    Standard Astrom back-calculation. The integrator is updated by
    :math:`K_i T_s e_k + (u_k^{sat} - u_k^{raw})`. Smooth, continuous,
    decoupled from the saturation transient.

``"clamp"``
    Conditional integrator clamping. When the output is saturated, the
    integrator is *forced* to :math:`u^{sat} - K_p e` so that the
    unsaturated computation immediately reproduces the saturated value.
    Discontinuous at the saturation boundary but yields the textbook
    steady-state :math:`I = u^{sat} - K_p e` exactly.

References
----------
.. [Aas95] K. J. Astrom, T. Hagglund, *PID Controllers*, 2nd ed., 1995,
   sec. 3.5 (back-calculation).
.. [Fra09] J. R. Franklin, *Feedback Control of Dynamic Systems*, 6th
   ed., 2009, sec. 9.4 (conditional integration).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

AntiWindup = Literal["backcalc", "clamp"]


def _clip(x: float, lim: float | None) -> float:
    if lim is None:
        return x
    if x > lim:
        return lim
    if x < -lim:
        return -lim
    return x


@dataclass
class PI:
    """Discrete PI controller.

    Parameters
    ----------
    Kp, Ki : float
        Proportional and integral gains. ``Ki`` is in :math:`1/s`.
    dt : float
        Sample period in seconds.
    out_limit : float | None, default ``None``
        Symmetric output saturation, :math:`|u| \\le \\mathrm{out\\_limit}`.
        ``None`` disables saturation (anti-windup becomes a no-op).
    anti_windup : ``"backcalc"`` or ``"clamp"``, default ``"backcalc"``
        Anti-windup scheme. See module docstring.
    """

    Kp: float
    Ki: float
    dt: float
    out_limit: float | None = None
    anti_windup: AntiWindup = "backcalc"
    integ: float = field(default=0.0, init=False)
    last_u: float = field(default=0.0, init=False)

    def reset(self) -> None:
        self.integ = 0.0
        self.last_u = 0.0

    def step(self, error: float) -> float:
        u_raw = self.Kp * error + self.integ

        if self.out_limit is None:
            self.integ += self.Ki * error * self.dt
            self.last_u = u_raw
            return u_raw

        u_sat = _clip(u_raw, self.out_limit)

        if self.anti_windup == "backcalc":
            # Standard back-calculation: explicit feedback term
            # (u_sat - u_raw). Equivalent to a continuous-time
            # back-calc gain of 1/dt; tracking error decays in O(dt).
            self.integ += self.Ki * error * self.dt + (u_sat - u_raw)
        else:  # "clamp"
            # Conditional integration: freeze (and pin) the integrator
            # when the output is at the saturation boundary *and* the
            # current error would push it deeper into saturation. The
            # >= comparison is essential -- using strict inequality
            # releases the integrator at exact-boundary samples and the
            # steady-state value drifts by O(Ki*e*dt).
            would_push_up = u_raw >= self.out_limit and error > 0
            would_push_dn = u_raw <= -self.out_limit and error < 0
            if would_push_up or would_push_dn:
                # Pin the integrator to the value that reproduces u_sat
                # at the *next* sample (so I_k = u_sat - Kp*e_k exactly).
                self.integ = u_sat - self.Kp * error
            else:
                self.integ += self.Ki * error * self.dt

        self.last_u = u_sat
        return u_sat
