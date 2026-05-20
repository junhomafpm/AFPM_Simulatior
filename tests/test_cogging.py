"""Geometry-driven cogging-torque sanity tests.

These tests do *not* assert absolute amplitudes (the closed-form result
is only correct in scaling -- absolute level is the user-tunable
``K_cog`` multiplier's responsibility). They lock down the *qualitative
dependencies* that make the model physically meaningful:

* Zero pole-arc cancellation point  -> T_n1 -> 0
* Larger airgap                      -> smaller cogging
* Thicker / stronger magnets         -> larger cogging
* More slots (LCM increases)         -> smaller cogging
* K_cog scales linearly
"""

from __future__ import annotations

import math
import sys

import pytest
from PySide6.QtCore import QCoreApplication

from afpm_studio.geometry import AFPMConfig, Topology
from afpm_studio.sim import PhysicsEngine
from afpm_studio.sim.cogging import cogging_amplitudes, cogging_order


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication(sys.argv)


# ---------------------------------------------------------------------------
# Closed-form sanity
# ---------------------------------------------------------------------------
def test_default_cfg_yields_positive_first_harmonic() -> None:
    T1, T2 = cogging_amplitudes(AFPMConfig())
    assert T1 > 0.0
    assert T2 >= 0.0
    assert T1 >= T2, "first harmonic must dominate the second"


def test_cogging_order_matches_lcm() -> None:
    cfg = AFPMConfig(Q_s=24, p_pairs=8)
    assert cogging_order(cfg) == math.lcm(24, 16)


@pytest.mark.parametrize("p_pairs,Q_s", [(4, 12), (6, 18), (8, 24), (10, 30)])
def test_alpha_p_cancellation_nulls_first_harmonic(p_pairs: int, Q_s: int) -> None:
    """Pick alpha_p so that the closed-form sin factor is exactly 0.

    Cancellation happens when ``alpha_p * N_c / (2p)`` is an integer.
    For these (p, Q_s) pairs the simplest non-trivial integer is 1, so
    ``alpha_p = (2p) / N_c``. The first-harmonic amplitude must drop to
    machine epsilon at that point.
    """
    N_c = math.lcm(Q_s, 2 * p_pairs)
    alpha_p_null = (2 * p_pairs) / N_c
    cfg = AFPMConfig(p_pairs=p_pairs, Q_s=Q_s, alpha_p=alpha_p_null)
    T1, _ = cogging_amplitudes(cfg)
    # alpha_p_null may be 1.0 (full pole arc) which is geometrically
    # degenerate; skip that case so the test stays physically meaningful.
    if alpha_p_null >= 1.0:
        pytest.skip("cancellation alpha_p degenerates to a full pole arc")
    assert T1 == pytest.approx(0.0, abs=1e-12), (
        f"expected null cogging at alpha_p={alpha_p_null:.4f}, got {T1:.6g}"
    )


def test_airgap_increase_attenuates_cogging() -> None:
    cfg_small = AFPMConfig(g=0.0005)
    cfg_large = AFPMConfig(g=0.0030)
    T1_small, _ = cogging_amplitudes(cfg_small)
    T1_large, _ = cogging_amplitudes(cfg_large)
    assert T1_large < T1_small, (
        f"larger airgap should attenuate cogging "
        f"(g=0.5mm -> {T1_small:.4g}, g=3mm -> {T1_large:.4g})"
    )


def test_magnet_thickness_amplifies_cogging() -> None:
    cfg_thin = AFPMConfig(h_m=0.003)
    cfg_thick = AFPMConfig(h_m=0.010)
    T1_thin, _ = cogging_amplitudes(cfg_thin)
    T1_thick, _ = cogging_amplitudes(cfg_thick)
    assert T1_thick > T1_thin


def test_remanence_squared_scaling() -> None:
    """T_cog ~ B_r^2: doubling B_r quadruples the amplitude."""
    cfg_1 = AFPMConfig(Br=1.0)
    cfg_2 = AFPMConfig(Br=2.0)
    T1_1, _ = cogging_amplitudes(cfg_1)
    T1_2, _ = cogging_amplitudes(cfg_2)
    assert T1_2 == pytest.approx(4.0 * T1_1, rel=1e-9)


def test_K_cog_linear_scaling() -> None:
    cfg = AFPMConfig()
    T1_a, T2_a = cogging_amplitudes(cfg, K_cog=1.0)
    T1_b, T2_b = cogging_amplitudes(cfg, K_cog=2.5)
    assert T1_b == pytest.approx(2.5 * T1_a, rel=1e-12)
    assert T2_b == pytest.approx(2.5 * T2_a, rel=1e-12)


def test_rejects_invalid_geometry() -> None:
    with pytest.raises(ValueError):
        cogging_amplitudes(AFPMConfig(g=0.0))
    with pytest.raises(ValueError):
        cogging_amplitudes(AFPMConfig(p_pairs=0))


# ---------------------------------------------------------------------------
# Engine integration
# ---------------------------------------------------------------------------
def test_engine_starts_with_zero_cogging_until_geometry_applied(qapp) -> None:
    """A bare engine has no geometry context -> no cogging."""
    eng = PhysicsEngine(threaded=False)
    assert eng._model.T_cog_amp == 0.0   # noqa: SLF001
    assert eng._model.T_cog_amp2 == 0.0  # noqa: SLF001


def test_apply_geometry_populates_cogging_amps(qapp) -> None:
    eng = PhysicsEngine(threaded=False)
    cfg = AFPMConfig(topology=Topology.YASA)
    eng.apply_geometry(cfg)
    expected_T1, expected_T2 = cogging_amplitudes(cfg, K_cog=1.0)
    assert eng._model.T_cog_amp == pytest.approx(expected_T1)   # noqa: SLF001
    assert eng._model.T_cog_amp2 == pytest.approx(expected_T2)  # noqa: SLF001
    assert eng._model.N_lcm == math.lcm(cfg.Q_s, 2 * cfg.p_pairs)  # noqa: SLF001


def test_set_cogging_scale_rescales_in_place(qapp) -> None:
    eng = PhysicsEngine(threaded=False)
    cfg = AFPMConfig()
    eng.apply_geometry(cfg)
    T1_before = eng._model.T_cog_amp  # noqa: SLF001
    eng.set_cogging_scale(3.0)
    assert eng._model.T_cog_amp == pytest.approx(3.0 * T1_before)  # noqa: SLF001


def test_set_slot_count_changes_cogging_amplitude(qapp) -> None:
    """Re-running with a different Q_s after apply_geometry must move T_cog.

    Q_s=24 / 2p=16 -> LCM=48. Q_s=25 / 2p=16 -> LCM=400. The 8x bump in
    spatial order multiplies the airgap-attenuation exponent by 8 so the
    amplitude collapses by orders of magnitude. (Q_s=48 would have given
    the same LCM as Q_s=24 -- a poor sensitivity choice.)
    """
    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig(Q_s=24, p_pairs=8))
    T1_24 = eng._model.T_cog_amp  # noqa: SLF001
    eng.set_slot_count(25)
    T1_25 = eng._model.T_cog_amp  # noqa: SLF001
    assert T1_25 < T1_24
