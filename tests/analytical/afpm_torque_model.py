"""Backward-compatible re-export.

The analytical AFPM torque model was promoted from a test fixture to a
runtime module (:mod:`afpm_studio.sim.torque_model`) in Step 1.7 -- it
now drives the live :class:`afpm_studio.sim.PhysicsEngine`. This shim
keeps existing test imports working.
"""

from __future__ import annotations

from afpm_studio.sim.torque_model import AnalyticalAFPM

__all__ = ["AnalyticalAFPM"]
