"""Discrete proportional-integral controller with back-calculation anti-windup.

Update law for sample *k* with period :math:`T_s = \\mathrm{dt\\_s}`:

.. math::
    u_k^{\\mathrm{raw}} &= K_p\\, e_k + I_k

    u_k^{\\mathrm{sat}} &= \\mathrm{clip}\\big(u_k^{\\mathrm{raw}},
                                                -u_{\\max},\\, u_{\\max}\\big)

    I_{k+1} &= \\mathrm{clip}\\!\\left(
        I_k + K_i T_s e_k + K_i T_s\\,(u_k^{\\mathrm{sat}} - u_k^{\\mathrm{raw}}),
        -I_{\\max},\\, I_{\\max}\\right)

The :math:`(u^{\\mathrm{sat}} - u^{\\mathrm{raw}})` term is the standard
back-calculation feedback that discharges the integrator when the output
saturates (see [Aas95]_, sec. 3.5). The default back-calculation gain
:math:`K_t = K_i` is the common choice and avoids an additional tuning
knob.

References
----------
.. [Aas95] K. J. Astrom, T. Hagglund, *PID Controllers*, 2nd ed., 1995.
"""

from __future__ import annotations

from ...config.controller_config import PIConfig


def _clip(x: float, lim: float) -> float:
    if x > lim:
        return lim
    if x < -lim:
        return -lim
    return x


class PI:
    """Discrete PI with back-calculation anti-windup.

    Parameters
    ----------
    cfg : :class:`afpm_studio.config.PIConfig`
        Gain configuration. May be replaced at runtime via
        :meth:`update_config` -- integrator state is preserved.
    """

    __slots__ = ("_cfg", "_integral", "_last_u")

    def __init__(self, cfg: PIConfig) -> None:
        self._cfg = cfg
        self._integral: float = 0.0
        self._last_u: float = 0.0

    # ---- introspection ----------------------------------------------------
    @property
    def cfg(self) -> PIConfig:
        return self._cfg

    @property
    def integral_state(self) -> float:
        return self._integral

    @property
    def last_output(self) -> float:
        return self._last_u

    # ---- lifecycle --------------------------------------------------------
    def update_config(self, cfg: PIConfig) -> None:
        """Replace gains at runtime, preserving (and re-clamping) the integrator."""
        self._cfg = cfg
        self._integral = _clip(self._integral, cfg.integrator_limit)

    def reset(self) -> None:
        self._integral = 0.0
        self._last_u = 0.0

    # ---- core step --------------------------------------------------------
    def step(self, error: float) -> float:
        """Advance one sample. Returns the saturated output."""
        cfg = self._cfg
        u_raw = cfg.Kp * error + self._integral
        u_sat = _clip(u_raw, cfg.output_limit)
        # Forward-Euler integration plus back-calculation anti-windup (Kt = Ki).
        self._integral += cfg.Ki * cfg.dt_s * (error + (u_sat - u_raw))
        self._integral = _clip(self._integral, cfg.integrator_limit)
        self._last_u = u_sat
        return u_sat
