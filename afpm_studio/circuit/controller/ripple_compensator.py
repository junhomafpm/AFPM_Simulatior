"""Torque-ripple compensation via synchronous-frame harmonic PIs.

The compensator is an *outer* shaping loop: it consumes a torque error
:math:`e_T = T^* - \\hat{T}` and emits a current correction
:math:`\\Delta i_q^*` that is added to the outer speed / torque loop's
:math:`i_q` reference. Each :class:`HarmonicCompensator` targets a single
torque-ripple harmonic order *h* (typically 6 and 12 for 3-phase machines
with surface PMs): the error is rotated by :math:`e^{-j h \\theta_e}` into
a synchronous frame where the *h*-th harmonic becomes DC and can be driven
to zero by a standard PI, then rotated back. See [Mat01]_.

Cogging torque is a property of the rotor / stator alone and does **not**
necessarily appear in the rotor-electrical harmonic set. Rather than
burning integrator bandwidth on it, this compensator accepts an optional
feed-forward LUT :math:`\\hat{i}_q^{ff}(\\theta_m)` (produced by a Step-4
FEM sweep at :math:`i_q = 0`) and adds it directly to
:math:`\\Delta i_q^*`.

Plug points after Steps 4-6:

* :math:`\\hat{T}` source: Maxwell-stress torque from the 2.5D FEM
  (Step 5) or a torque observer (Step 6).
* :math:`\\theta_e` source: rotor position from the simulator's mechanical
  state.
* Outer reference: :math:`i_q^* \\leftarrow i_q^{*\\,\\mathrm{outer}}
  + \\Delta i_q^*`.

References
----------
.. [Mat01] Mattavelli, IEEE Trans. Ind. Appl., 37(3), 2001.
.. [Pyr14] Pyrhonen et al., 2014, ch. 7.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable

import numpy as np

from ...config.controller_config import (
    HarmonicCompConfig,
    PIConfig,
    RippleCompConfig,
)
from .pi import PI

_TWO_PI = 2.0 * math.pi


class HarmonicCompensator:
    """Single-order synchronous-frame harmonic compensator.

    Holds two PIs operating on the in-phase and quadrature projections of
    the torque error onto :math:`e^{j h \\theta_e}`. The combined output
    is the synchronous-frame equivalent of a continuous-time resonant
    controller at :math:`h \\omega_e`.
    """

    __slots__ = ("_order", "_phase", "_pi_d", "_pi_q")

    def __init__(self, cfg: HarmonicCompConfig) -> None:
        self._order = int(cfg.order)
        self._phase = float(cfg.phase_offset_rad)
        # Each PI gets its own state; gains are shared via the same cfg.
        self._pi_d = PI(cfg.pi)
        self._pi_q = PI(cfg.pi)

    @property
    def order(self) -> int:
        return self._order

    def integrator_state(self) -> tuple[float, float]:
        """Return the (d-projection, q-projection) integrator states."""
        return (self._pi_d.integral_state, self._pi_q.integral_state)

    def update_config(self, cfg: HarmonicCompConfig) -> None:
        self._order = int(cfg.order)
        self._phase = float(cfg.phase_offset_rad)
        self._pi_d.update_config(cfg.pi)
        self._pi_q.update_config(cfg.pi)

    def reset(self) -> None:
        self._pi_d.reset()
        self._pi_q.reset()

    def step(self, error: float, theta_e: float) -> float:
        """One sample. Returns the harmonic's contribution to delta-i_q*."""
        ang = self._order * theta_e + self._phase
        c = math.cos(ang)
        s = math.sin(ang)
        # De-modulate to the rotating frame using e^{-j*ang}.
        e_d = error * c
        e_q = -error * s
        u_d = self._pi_d.step(e_d)
        u_q = self._pi_q.step(e_q)
        # Re-modulate back via e^{+j*ang}.
        return u_d * c - u_q * s


class RippleCompensator:
    """Bank of :class:`HarmonicCompensator` instances + optional cogging LUT.

    Parameters
    ----------
    cfg : :class:`afpm_studio.config.RippleCompConfig`
        Configuration. The cogging LUT is loaded eagerly from
        :attr:`RippleCompConfig.cogging_lut_path` when set; alternatively
        pass an in-memory numpy array to :meth:`set_cogging_lut`.
    """

    def __init__(self, cfg: RippleCompConfig) -> None:
        self._cfg = cfg
        self._comps: list[HarmonicCompensator] = [
            HarmonicCompensator(c) for c in cfg.comps
        ]
        self._cogging_lut: np.ndarray | None = None
        if cfg.cogging_lut_path is not None:
            self._cogging_lut = self._load_lut(cfg.cogging_lut_path)

    # ---- introspection ----------------------------------------------------
    @property
    def cfg(self) -> RippleCompConfig:
        return self._cfg

    @property
    def enabled(self) -> bool:
        return self._cfg.enabled

    @property
    def compensators(self) -> tuple[HarmonicCompensator, ...]:
        """Per-harmonic compensators, in configured order."""
        return tuple(self._comps)

    @property
    def cogging_lut(self) -> np.ndarray | None:
        return self._cogging_lut

    # ---- runtime config ---------------------------------------------------
    def update_config(self, cfg: RippleCompConfig) -> None:
        """Replace configuration, preserving integrator state where possible.

        If a harmonic order persists between the old and new bank, that
        compensator's integrator survives the retune. Removed orders are
        dropped; newly-introduced orders start at zero.
        """
        old_by_order = {c.order: c for c in self._comps}
        new_comps: list[HarmonicCompensator] = []
        for sub_cfg in cfg.comps:
            existing = old_by_order.get(int(sub_cfg.order))
            if existing is not None:
                existing.update_config(sub_cfg)
                new_comps.append(existing)
            else:
                new_comps.append(HarmonicCompensator(sub_cfg))
        self._cfg = cfg
        self._comps = new_comps
        # The cogging LUT comes from a path-source-of-truth. Explicit None
        # in the new config clears any cached LUT; an in-memory override
        # via set_cogging_lut() must be reapplied after a path-only swap.
        if cfg.cogging_lut_path is None:
            self._cogging_lut = None
        else:
            self._cogging_lut = self._load_lut(cfg.cogging_lut_path)

    def reset(self) -> None:
        for c in self._comps:
            c.reset()

    # ---- cogging LUT ------------------------------------------------------
    def set_cogging_lut(self, lut: Iterable[float] | None) -> None:
        """Override the in-memory cogging feed-forward LUT.

        Pass ``None`` to disable. The LUT is sampled uniformly over
        :math:`[0, 2\\pi)` mechanical angle.
        """
        if lut is None:
            self._cogging_lut = None
            return
        arr = np.asarray(list(lut), dtype=float).ravel()
        if arr.size < 4:
            raise ValueError("Cogging LUT needs at least 4 samples.")
        self._cogging_lut = arr

    @staticmethod
    def _load_lut(path: Path) -> np.ndarray:
        p = Path(path)
        if p.suffix.lower() == ".npy":
            return np.asarray(np.load(p), dtype=float).ravel()
        return np.loadtxt(p, delimiter=",").ravel()

    # ---- core step --------------------------------------------------------
    def step(
        self,
        torque_ref: float,
        torque_meas: float,
        theta_e: float,
        theta_m: float,
    ) -> float:
        """Return the current correction :math:`\\Delta i_q^*` for this sample."""
        if not self._cfg.enabled:
            return 0.0
        err = torque_ref - torque_meas
        out = 0.0
        for c in self._comps:
            out += c.step(err, theta_e)
        if self._cogging_lut is not None:
            n = self._cogging_lut.size
            # Wrap theta_m into [0, 2*pi) without using fmod (sign edge cases).
            theta_w = theta_m - _TWO_PI * math.floor(theta_m / _TWO_PI)
            idx = int(theta_w / _TWO_PI * n) % n
            out += float(self._cogging_lut[idx])
        return out
