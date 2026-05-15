"""Controller configuration models.

Covers:

* :class:`PIConfig` -- the discrete PI shared by the outer torque/speed
  loop, the inner d/q current loops (Step 6) and every
  :class:`HarmonicCompConfig` inside the ripple bank.
* :class:`HarmonicCompConfig` -- a single synchronous-frame PI pair
  targeting one harmonic order of the torque-ripple spectrum.
* :class:`RippleCompConfig` -- a bank of harmonic compensators plus an
  optional cogging-torque feed-forward LUT path.

References
----------
.. [Mat01] P. Mattavelli, "Synchronous-frame harmonic control for
   high-performance AC power supplies", IEEE Trans. Ind. Appl., vol. 37,
   no. 3, May/Jun. 2001, pp. 864-872.
.. [Pyr14] Pyrhonen, Jokinen, Hrabovcova, *Design of Rotating Electrical
   Machines*, 2nd ed., Wiley, 2014, ch. 7 (torque-harmonic content).
.. [Aas95] K. J. Astrom, T. Hagglund, *PID Controllers*, 2nd ed., 1995,
   sec. 3.5 (back-calculation anti-windup).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

from pydantic import Field, PositiveFloat, model_validator

from .base import BaseConfig


class PIConfig(BaseConfig):
    """Discrete PI controller with back-calculation anti-windup.

    The default gains are deliberately low so an unconfigured instance does
    nothing useful: every consumer must tune for its loop.

    Notes
    -----
    Discretisation is forward-Euler (sufficient for the bandwidths AFPM
    drives operate at). Stability check: keep :math:`K_i \\, T_s \\ll 1`.
    """

    Kp: float = Field(0.0, ge=0.0, description="Proportional gain")
    Ki: float = Field(0.0, ge=0.0, description="Integral gain [1/s]")
    dt_s: PositiveFloat = Field(1.0e-5, description="Sample period [s]")
    output_limit: PositiveFloat = Field(
        1.0e6, description="Symmetric output saturation, |u| <= output_limit"
    )
    integrator_limit: PositiveFloat = Field(
        1.0e6, description="Symmetric anti-windup clamp on integral state"
    )


class HarmonicCompConfig(BaseConfig):
    """Single-order harmonic compensator (synchronous-frame PI pair).

    The compensator rotates the torque error by :math:`e^{-j h \\theta_e}`
    into a frame where the *h*-th harmonic appears as DC, runs a PI on the
    in-phase and quadrature projections, then rotates back. This is the
    synchronous-frame equivalent of a resonant controller at the *h*-th
    electrical harmonic (see [Mat01]_).
    """

    order: int = Field(
        6, ge=1, le=48, description="Electrical harmonic order to null (typ. 6, 12, 18)"
    )
    pi: PIConfig = Field(
        default_factory=lambda: PIConfig(Kp=0.0, Ki=2000.0, dt_s=1.0e-5),
        description="Shared PI gains applied to both d- and q-projections",
    )
    phase_offset_rad: float = Field(
        0.0,
        ge=-math.pi,
        le=math.pi,
        description="Phase lead/lag to compensate plant + measurement delay",
    )


class RippleCompConfig(BaseConfig):
    """Bank of harmonic compensators plus optional cogging feed-forward.

    The cogging LUT (when populated -- typically from a Step-4 FEM open-
    circuit sweep) is indexed uniformly over :math:`[0, 2\\pi)` mechanical
    angle and added directly to :math:`\\Delta i_q^*` before the harmonic
    bank, eliminating the dominant quasi-static ripple component without
    consuming integrator bandwidth.
    """

    enabled: bool = True
    comps: list[HarmonicCompConfig] = Field(
        default_factory=lambda: [
            HarmonicCompConfig(order=6),
            HarmonicCompConfig(order=12),
        ],
        min_length=1,
        description="Bank of per-harmonic compensators (unique orders).",
    )
    cogging_lut_path: Optional[Path] = Field(
        None,
        description="Optional .npy / .csv file with i_q^ff(theta_m) samples",
    )

    @model_validator(mode="after")
    def _no_duplicate_orders(self) -> "RippleCompConfig":
        orders = [c.order for c in self.comps]
        if len(orders) != len(set(orders)):
            raise ValueError("Duplicate harmonic orders in compensator bank")
        return self
