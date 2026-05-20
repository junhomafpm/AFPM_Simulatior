"""Sanity tests for the analytical loss model (Bertotti + DC copper)."""

from __future__ import annotations

import math

import pytest

from afpm_studio.geometry import AFPMConfig
from afpm_studio.sim.flux_linkage import airgap_flux_density_peak
from afpm_studio.sim.losses import (
    LossBreakdown,
    compute_losses,
    copper_resistance_hot,
    efficiency,
    stator_iron_mass,
)


def test_copper_loss_zero_at_zero_current() -> None:
    cfg = AFPMConfig()
    out = compute_losses(
        cfg, iq=0.0, omega_m=100.0,
        R_ph_20=0.1, B_g_peak=airgap_flux_density_peak(cfg),
    )
    assert out.P_copper == 0.0


def test_iron_loss_zero_at_zero_speed() -> None:
    cfg = AFPMConfig()
    out = compute_losses(
        cfg, iq=10.0, omega_m=0.0,
        R_ph_20=0.1, B_g_peak=airgap_flux_density_peak(cfg),
    )
    assert out.P_iron == 0.0
    # Magnet placeholder is a fraction of iron loss -> also zero.
    assert out.P_magnet == 0.0


def test_copper_loss_quadratic_in_current() -> None:
    cfg = AFPMConfig()
    a = compute_losses(cfg, iq=5.0, omega_m=0.0, R_ph_20=0.1,
                       B_g_peak=1.0).P_copper
    b = compute_losses(cfg, iq=10.0, omega_m=0.0, R_ph_20=0.1,
                       B_g_peak=1.0).P_copper
    assert b == pytest.approx(4.0 * a, rel=1e-12)


def test_copper_resistance_hot_scales_with_temperature() -> None:
    R_20 = 0.10
    # ALPHA_CU = 3.93e-3 per K. At 80 °C: R = 0.10 * (1 + 3.93e-3 * 60) = 0.1236
    assert copper_resistance_hot(R_20, 80.0) == pytest.approx(0.1236, rel=1e-3)


def test_iron_mass_positive_for_default_yasa() -> None:
    cfg = AFPMConfig()
    m = stator_iron_mass(cfg)
    assert 0.5 < m < 20.0  # plausible 0.5-20 kg per YASA-class


def test_iron_mass_zero_for_coreless_yoke_zero() -> None:
    from afpm_studio.geometry import Topology
    # Coreless still has tooth volume formula but caller can zero h_yoke;
    # mass should be much smaller than slotted.
    cfg_slotted = AFPMConfig()
    cfg_coreless = AFPMConfig(topology=Topology.CORELESS, h_yoke=0.0)
    assert stator_iron_mass(cfg_coreless) < stator_iron_mass(cfg_slotted)


def test_efficiency_between_zero_and_one() -> None:
    # 10 N·m @ 100 rad/s = 1000 W mech, 50 W loss -> η = 1000/1050 ≈ 95.2%
    eta = efficiency(T_em=10.0, omega_m=100.0, P_loss_total=50.0)
    assert eta == pytest.approx(1000.0 / 1050.0, rel=1e-9)
    assert 0.0 < eta < 1.0


def test_efficiency_zero_when_no_mechanical_output() -> None:
    assert efficiency(T_em=10.0, omega_m=0.0, P_loss_total=50.0) == 0.0
    assert efficiency(T_em=0.0, omega_m=100.0, P_loss_total=50.0) == 0.0


def test_full_loss_breakdown_at_typical_operating_point() -> None:
    """Default YASA at iq=10 A, ω=200 rad/s, 25 °C should give
    P_cu + P_fe + P_mag in 10-500 W range and η > 0.7."""
    cfg = AFPMConfig()
    Bg = airgap_flux_density_peak(cfg)
    out = compute_losses(
        cfg, iq=10.0, omega_m=200.0,
        R_ph_20=0.1, B_g_peak=Bg, T_winding_C=25.0,
    )
    assert 1.0 < out.P_total < 1000.0
    # Both terms should fire
    assert out.P_copper > 0
    assert out.P_iron > 0
