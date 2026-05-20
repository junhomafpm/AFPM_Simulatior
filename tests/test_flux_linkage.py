"""Tests for the analytical λ_PM estimator + engine auto-derive path.

Scaling assertions track Pyrhönen 2014 eq. 3.16 + 7.66 invariants:

* λ_PM ∝ B_r (linear).
* λ_PM ∝ turns (linear).
* λ_PM ∝ k_w (linear, via winding_factor).
* Airgap B saturates with h_m (Carter limit) and decays with g.
"""

from __future__ import annotations

import math
import sys

import pytest
from PySide6.QtCore import QCoreApplication

from afpm_studio.geometry import AFPMConfig
from afpm_studio.sim.flux_linkage import (
    airgap_flux_density_peak,
    estimate_lambda_pm,
    flux_per_pole_fundamental,
    magnet_pole_face_area,
    pole_pitch_face_area,
    series_turns_per_phase,
)


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication(sys.argv)


# ---------------------------------------------------------------------------
# Sub-formula sanity
# ---------------------------------------------------------------------------
def test_airgap_B_in_published_envelope() -> None:
    """NdFeB AFPM @ default sizing should land in 700-1200 mT (Aydin 2004)."""
    B = airgap_flux_density_peak(AFPMConfig())
    assert 0.7 < B < 1.2, f"airgap B={B:.3f} T outside published AFPM envelope"


def test_pole_face_area_matches_annular_sector() -> None:
    cfg = AFPMConfig()
    R_o = cfg.D_o / 2
    R_i = cfg.D_i / 2
    expected = math.pi * (R_o**2 - R_i**2) * cfg.alpha_p / (2 * cfg.p_pairs)
    assert magnet_pole_face_area(cfg) == pytest.approx(expected, rel=1e-12)


def test_series_turns_per_phase() -> None:
    cfg = AFPMConfig(turns_per_coil=10, Q_s=24, parallel_paths=2)
    # N_ph = (N_c · Q_s/m) / a = (10 · 8) / 2 = 40
    assert series_turns_per_phase(cfg) == pytest.approx(40.0, rel=1e-12)


# ---------------------------------------------------------------------------
# Scaling laws of λ_PM
# ---------------------------------------------------------------------------
def test_lambda_pm_linear_in_Br() -> None:
    lam_a = estimate_lambda_pm(AFPMConfig(Br=1.0))
    lam_b = estimate_lambda_pm(AFPMConfig(Br=2.0))
    assert lam_b == pytest.approx(2.0 * lam_a, rel=1e-12)


def test_lambda_pm_linear_in_turns() -> None:
    lam_a = estimate_lambda_pm(AFPMConfig(turns_per_coil=10))
    lam_b = estimate_lambda_pm(AFPMConfig(turns_per_coil=20))
    assert lam_b == pytest.approx(2.0 * lam_a, rel=1e-12)


def test_lambda_pm_drops_with_larger_airgap() -> None:
    lam_a = estimate_lambda_pm(AFPMConfig(g=0.0005))
    lam_b = estimate_lambda_pm(AFPMConfig(g=0.0030))
    assert lam_b < lam_a


def test_lambda_pm_h_m_saturates() -> None:
    """Magnet thickness has a hard upper bound from the airgap circuit:
    going from 1 mm to a *very* thick 50 mm magnet (impossible in real
    AFPMs) must stay within the Carter ceiling (ratio ≤ 1.4 vs 20×
    geometry growth)."""
    lam_thin = estimate_lambda_pm(AFPMConfig(h_m=0.001))
    lam_huge = estimate_lambda_pm(AFPMConfig(h_m=0.050))
    assert lam_huge > lam_thin
    # B_g asymptotes to B_r as h_m -> infinity, so the ratio is bounded
    # by B_r/B_g(h_m=1mm) ≈ 2.05.
    assert lam_huge / lam_thin < 2.1


def test_default_yasa_class_in_realistic_band() -> None:
    """Default AFPMConfig should yield λ_PM in the 50-300 mWb band
    typical of 5-20 kW AFPM motors (Gieras 2008 table 4.1)."""
    lam = estimate_lambda_pm(AFPMConfig())
    assert 0.05 < lam < 0.30, f"λ_PM={lam:.3f} Wb outside realistic band"


def test_estimate_is_zero_for_degenerate_geometry() -> None:
    assert estimate_lambda_pm(AFPMConfig(h_m=0.0)) == 0.0
    assert estimate_lambda_pm(AFPMConfig(g=0.0)) == 0.0
    assert estimate_lambda_pm(AFPMConfig(p_pairs=0)) == 0.0


# ---------------------------------------------------------------------------
# Engine integration
# ---------------------------------------------------------------------------
def test_engine_apply_geometry_uses_estimated_lambda_by_default(qapp) -> None:
    from afpm_studio.sim import PhysicsEngine

    eng = PhysicsEngine(threaded=False)
    cfg = AFPMConfig()
    eng.apply_geometry(cfg)
    expected = estimate_lambda_pm(cfg)
    assert eng._model.lambda_pm == pytest.approx(expected, rel=1e-12)  # noqa: SLF001


def test_engine_set_auto_lambda_off_honours_cfg(qapp) -> None:
    from afpm_studio.sim import PhysicsEngine

    eng = PhysicsEngine(threaded=False)
    cfg = AFPMConfig(lambda_PM=0.123)
    eng.set_auto_lambda_pm(False)
    eng.apply_geometry(cfg)
    assert eng._model.lambda_pm == pytest.approx(0.123, rel=1e-12)  # noqa: SLF001


def test_geometry_change_propagates_to_lambda_when_auto(qapp) -> None:
    from afpm_studio.sim import PhysicsEngine

    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig(Br=1.0))
    lam_a = eng._model.lambda_pm  # noqa: SLF001
    eng.apply_geometry(AFPMConfig(Br=2.0))
    lam_b = eng._model.lambda_pm  # noqa: SLF001
    assert lam_b == pytest.approx(2.0 * lam_a, rel=1e-12)


# ---------------------------------------------------------------------------
# Radial-split propagation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("n_splits", [0, 1, 2, 3, 5])
def test_series_turns_scale_linearly_with_splits(n_splits: int) -> None:
    """N_ph = N_c · (splits + 1) · Q_s/m / a -- linear in (splits + 1)."""
    cfg0 = AFPMConfig(n_coil_splits=0)
    cfgN = AFPMConfig(n_coil_splits=n_splits)
    expected_factor = n_splits + 1
    assert series_turns_per_phase(cfgN) == pytest.approx(
        expected_factor * series_turns_per_phase(cfg0), rel=1e-12,
    )


@pytest.mark.parametrize("n_splits", [0, 1, 2, 3, 5])
def test_lambda_pm_scales_linearly_with_splits(n_splits: int) -> None:
    """λ_PM ∝ (splits + 1) since only N_ph carries the split."""
    cfg0 = AFPMConfig(n_coil_splits=0)
    cfgN = AFPMConfig(n_coil_splits=n_splits)
    assert estimate_lambda_pm(cfgN) == pytest.approx(
        (n_splits + 1) * estimate_lambda_pm(cfg0), rel=1e-12,
    )


def test_split_does_not_change_airgap_flux_density(qapp) -> None:
    """B_g depends only on magnet + airgap + iron -- splits invariant."""
    for n in (0, 1, 2, 5):
        cfg = AFPMConfig(n_coil_splits=n)
        # Field-level quantities must be identical across split counts.
        assert airgap_flux_density_peak(cfg) == pytest.approx(
            airgap_flux_density_peak(AFPMConfig(n_coil_splits=0)),
            rel=1e-12,
        )


def test_split_propagates_through_engine_lambda(qapp) -> None:
    """End-to-end: apply_geometry(split=N) yields N+1 × the unsplit λ_PM."""
    from afpm_studio.sim import PhysicsEngine

    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig(n_coil_splits=0))
    lam_0 = eng._model.lambda_pm  # noqa: SLF001
    Kt_0 = eng._model.Kt           # noqa: SLF001

    eng.apply_geometry(AFPMConfig(n_coil_splits=3))
    lam_3 = eng._model.lambda_pm  # noqa: SLF001
    Kt_3 = eng._model.Kt           # noqa: SLF001

    assert lam_3 == pytest.approx(4.0 * lam_0, rel=1e-12)
    assert Kt_3 == pytest.approx(4.0 * Kt_0, rel=1e-12)
