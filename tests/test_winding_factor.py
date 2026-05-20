"""Sanity tests for the analytical winding factor used by the plant.

These pin down the qualitative behaviour the engine relies on:

* ``k_w`` is in [0, 1].
* Integer-slot, full-pitch designs hit ``k_w = 1`` exactly.
* A mismatched Q_s / p combination collapses ``k_w`` (and therefore
  ``K_t``) so the user sees torque drop in the live scope.
"""

from __future__ import annotations

import math

import pytest

from afpm_studio.geometry import AFPMConfig
from afpm_studio.sim.winding_factor import winding_factor


def test_kw_is_unity_for_q_equals_1() -> None:
    """q = Q/(2p·m) = 1, full-pitch -> k_d = 1.0 exactly."""
    # 3-phase, m=3. q=1 means Q_s = 6p. Pick p=4 -> Q_s=24.
    # But q=1 with m=3 means alpha_se = pi/(3*1) = 60deg; k_d = sin(30deg)/(1*sin(30deg)) = 1.
    cfg = AFPMConfig(p_pairs=4, Q_s=24)  # q = 24/(8*3) = 1.0
    assert winding_factor(cfg) == pytest.approx(1.0, rel=1.0e-9)


def test_kw_is_within_unit_interval() -> None:
    for p in range(1, 20):
        for Q in range(3, 60, 3):
            cfg = AFPMConfig(p_pairs=p, Q_s=Q)
            kw = winding_factor(cfg)
            assert 0.0 <= kw <= 1.0, f"out-of-range k_w={kw} at p={p}, Q={Q}"


def test_fractional_slot_reduces_kw() -> None:
    """Q_s=24, p=8 is a classic FSCW (q=0.5); k_w should drop below 1.0."""
    cfg_int = AFPMConfig(p_pairs=4, Q_s=24)   # q=1
    cfg_frac = AFPMConfig(p_pairs=8, Q_s=24)  # q=0.5
    assert winding_factor(cfg_int) > winding_factor(cfg_frac)


def test_engine_recomputes_kw_on_apply_geometry() -> None:
    """apply_geometry must push the new k_w into the plant immediately."""
    from PySide6.QtCore import QCoreApplication
    import sys
    QCoreApplication.instance() or QCoreApplication(sys.argv)
    from afpm_studio.sim import PhysicsEngine

    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig(p_pairs=4, Q_s=24))   # q=1 -> kw≈1
    kw_good = eng._model.k_w  # noqa: SLF001
    Kt_good = eng._model.Kt   # noqa: SLF001

    eng.apply_geometry(AFPMConfig(p_pairs=8, Q_s=24))   # q=0.5 -> kw<1
    kw_bad = eng._model.k_w   # noqa: SLF001
    Kt_bad = eng._model.Kt    # noqa: SLF001

    assert kw_good > kw_bad
    # Torque-per-amp scales linearly with both p and k_w. Even though
    # poles doubled, the k_w collapse should make the FSCW Kt smaller
    # *per pole* -- but the user-visible Kt may go up because of 2x
    # poles. What we lock down here is just that kw moved.
    assert math.isfinite(Kt_good)
    assert math.isfinite(Kt_bad)


def test_set_slot_count_refreshes_kw() -> None:
    """Isolated Q_s edit should re-trigger winding-factor recompute."""
    from PySide6.QtCore import QCoreApplication
    import sys
    QCoreApplication.instance() or QCoreApplication(sys.argv)
    from afpm_studio.sim import PhysicsEngine

    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig(p_pairs=8, Q_s=24))
    kw_a = eng._model.k_w  # noqa: SLF001
    eng.set_slot_count(48)
    kw_b = eng._model.k_w  # noqa: SLF001
    assert kw_a != kw_b
