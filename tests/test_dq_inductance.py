"""Sanity tests for analytical dq inductance."""

from __future__ import annotations

import pytest

from afpm_studio.geometry import AFPMConfig
from afpm_studio.sim.dq_inductance import (
    dq_inductances,
    effective_airgap,
    magnetising_inductance,
)


def test_effective_airgap_includes_magnet_height() -> None:
    cfg = AFPMConfig(g=0.001, h_m=0.006)
    # g + h_m / 1.05 ≈ 0.001 + 0.00571 = 0.00671 m
    assert effective_airgap(cfg) == pytest.approx(0.00671, rel=1e-3)


def test_magnetising_inductance_positive_for_default_cfg() -> None:
    L = magnetising_inductance(AFPMConfig())
    assert L > 0.0
    # For YASA-class at 240 mm, typical L_ph is 0.1-5 mH.
    assert 1.0e-5 < L < 1.0e-2


def test_l_q_greater_than_l_d_due_to_saliency() -> None:
    """SPM AFPM has L_q ≥ L_d; default saliency ratio 1.05 gives ~5%."""
    dq = dq_inductances(AFPMConfig())
    assert dq.L_q > dq.L_d
    # Saliency total (with leakage on both axes) approaches 1
    assert dq.saliency_ratio > 1.0
    assert dq.saliency_ratio < 1.10


def test_leakage_default_is_15_percent() -> None:
    dq = dq_inductances(AFPMConfig())
    expected_leak = 0.15 * dq.L_ph_avg
    assert dq.L_leak == pytest.approx(expected_leak, rel=1e-12)


def test_inductance_scales_with_turns_squared() -> None:
    """L ∝ N²: doubling turns quadruples inductance."""
    L_a = magnetising_inductance(AFPMConfig(turns_per_coil=10))
    L_b = magnetising_inductance(AFPMConfig(turns_per_coil=20))
    assert L_b == pytest.approx(4.0 * L_a, rel=1e-12)


def test_inductance_scales_with_split_squared() -> None:
    """Splits multiply N_ph linearly so L ∝ (splits+1)²."""
    L_0 = magnetising_inductance(AFPMConfig(n_coil_splits=0))
    L_3 = magnetising_inductance(AFPMConfig(n_coil_splits=3))
    assert L_3 == pytest.approx(16.0 * L_0, rel=1e-12)


def test_no_leakage_no_saliency_options() -> None:
    """saliency_ratio=1, leakage_ratio=0 -> pure magnetising = L_d = L_q."""
    dq = dq_inductances(AFPMConfig(), saliency_ratio=1.0, leakage_ratio=0.0)
    assert dq.L_d == pytest.approx(dq.L_q, rel=1e-12)
    assert dq.L_leak == 0.0
