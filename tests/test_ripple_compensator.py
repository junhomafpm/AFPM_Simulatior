"""Regression tests for the torque-ripple compensator (pre-Step-6).

These tests use the analytical AFPM torque model (no FEM) so they run in
milliseconds. They are *not* validation cases A-E (see PROMPT.md); their
job is to lock down the compensator's algorithmic behaviour before Steps
4-6 plug in real Maxwell-stress / observer torque sources.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from afpm_studio.circuit.controller import PI, RippleCompensator
from afpm_studio.config.controller_config import (
    HarmonicCompConfig,
    PIConfig,
    RippleCompConfig,
)
from tests.analytical.afpm_torque_model import AnalyticalAFPM, iq_for_torque


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _amp_at_order(signal: np.ndarray, order: int, samples_per_period: int) -> float:
    """Single-bin amplitude of the *order*-th harmonic of *signal*.

    Requires *signal* to span an integer number of electrical periods at
    *samples_per_period* samples each.
    """
    n_periods = signal.size // samples_per_period
    n = n_periods * samples_per_period
    if n_periods < 2:
        raise ValueError("Need >=2 electrical periods.")
    s = signal[-n:]
    spec = np.fft.rfft(s - s.mean())
    k = n_periods * order
    if k >= spec.size:
        raise ValueError("Order beyond Nyquist.")
    return 2.0 * abs(spec[k]) / n


def _run_closed_loop(
    model: AnalyticalAFPM,
    comp: RippleCompensator | None,
    t_ref: float,
    omega_m: float,
    dt: float,
    n_steps: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Drive the analytical model; return (T_e log, theta_e log)."""
    iq_base = iq_for_torque(model, t_ref)
    t_log = np.empty(n_steps, dtype=float)
    theta_log = np.empty(n_steps, dtype=float)
    theta_m = 0.0
    for k in range(n_steps):
        theta_e = theta_m * model.p_pairs
        if comp is None:
            t_e = model.torque(theta_e, theta_m, iq_base)
        else:
            # First sample the plant, then correct.
            t_e_pre = model.torque(theta_e, theta_m, iq_base)
            diq = comp.step(t_ref, t_e_pre, theta_e, theta_m)
            t_e = model.torque(theta_e, theta_m, iq_base + diq)
        t_log[k] = t_e
        theta_log[k] = theta_e
        theta_m += omega_m * dt
    return t_log, theta_log


@pytest.fixture
def model() -> AnalyticalAFPM:
    return AnalyticalAFPM(p_pairs=8, lambda_pm=0.08, a6=0.05, a12=0.02, T_cog_amp=0.0)


# ---------------------------------------------------------------------------
# PI behaviour
# ---------------------------------------------------------------------------
def test_pi_anti_windup_clamps_integral_state() -> None:
    pi = PI(
        PIConfig(Kp=1.0, Ki=100.0, dt_s=1.0e-4, output_limit=5.0, integrator_limit=10.0)
    )
    for _ in range(20_000):
        pi.step(1.0e3)  # huge persistent error -> saturate forever
    assert abs(pi.integral_state) <= 10.0 + 1.0e-9
    assert abs(pi.last_output) <= 5.0 + 1.0e-9


def test_pi_update_config_preserves_state() -> None:
    pi = PI(PIConfig(Kp=0.0, Ki=50.0, dt_s=1.0e-4))
    for _ in range(50):
        pi.step(1.0)
    state = pi.integral_state
    assert state > 0.0
    pi.update_config(PIConfig(Kp=2.0, Ki=200.0, dt_s=1.0e-4))
    assert pi.integral_state == state


# ---------------------------------------------------------------------------
# Plant fixture sanity
# ---------------------------------------------------------------------------
def test_baseline_plant_contains_6th_and_12th(model: AnalyticalAFPM) -> None:
    omega_m = 20.0
    samp = 360
    t_elec = 2 * math.pi / (omega_m * model.p_pairs)
    dt = t_elec / samp
    n = 8 * samp
    log, _ = _run_closed_loop(model, comp=None, t_ref=10.0,
                              omega_m=omega_m, dt=dt, n_steps=n)
    t_mean = float(log.mean())
    a6 = _amp_at_order(log, 6, samp)
    a12 = _amp_at_order(log, 12, samp)
    assert t_mean == pytest.approx(10.0, rel=1.0e-9)
    assert a6 / t_mean == pytest.approx(model.a6, rel=0.05)
    assert a12 / t_mean == pytest.approx(model.a12, rel=0.10)


# ---------------------------------------------------------------------------
# Closed-loop attenuation
# ---------------------------------------------------------------------------
def test_6th_and_12th_attenuated_with_compensator(model: AnalyticalAFPM) -> None:
    omega_m = 20.0
    samp = 1024
    t_elec = 2 * math.pi / (omega_m * model.p_pairs)
    dt = t_elec / samp
    # Keep Ki*dt comfortably < 1 for forward-Euler stability.
    cfg = RippleCompConfig(
        comps=[
            HarmonicCompConfig(order=6,  pi=PIConfig(Kp=0.0, Ki=2000.0, dt_s=dt)),
            HarmonicCompConfig(order=12, pi=PIConfig(Kp=0.0, Ki=1500.0, dt_s=dt)),
        ],
    )
    comp = RippleCompensator(cfg)
    # 60 electrical periods: 30 transient + 30 evaluated.
    n = 60 * samp
    log, _ = _run_closed_loop(model, comp=comp, t_ref=10.0,
                              omega_m=omega_m, dt=dt, n_steps=n)
    steady = log[-20 * samp:]
    t_mean = float(steady.mean())
    a6 = _amp_at_order(steady, 6, samp)
    a12 = _amp_at_order(steady, 12, samp)
    # Attenuation targets: each harmonic >= 10x reduction (>= -20 dB).
    assert a6 / t_mean < model.a6 * 0.10, f"6th-order ripple not attenuated: {a6/t_mean:.4f}"
    assert a12 / t_mean < model.a12 * 0.20, f"12th-order ripple not attenuated: {a12/t_mean:.4f}"


def test_disabled_compensator_returns_zero() -> None:
    comp = RippleCompensator(RippleCompConfig(enabled=False))
    assert comp.step(torque_ref=10.0, torque_meas=8.0, theta_e=1.2, theta_m=0.5) == 0.0


# ---------------------------------------------------------------------------
# Config validation
# ---------------------------------------------------------------------------
def test_duplicate_harmonic_orders_rejected() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        RippleCompConfig(
            comps=[HarmonicCompConfig(order=6), HarmonicCompConfig(order=6)]
        )


def test_negative_gain_rejected() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        PIConfig(Kp=-1.0)


# ---------------------------------------------------------------------------
# Cogging feed-forward
# ---------------------------------------------------------------------------
def test_cogging_lut_added_only_when_set() -> None:
    comp = RippleCompensator(RippleCompConfig())
    # Without LUT, error=0 and harmonic comps contribute 0 -> diq = 0.
    diq0 = comp.step(torque_ref=0.0, torque_meas=0.0, theta_e=0.5, theta_m=0.25)
    assert diq0 == pytest.approx(0.0, abs=1.0e-9)

    # With a 360-sample sine LUT, expect the sampled value at theta_m=0.25.
    n_lut = 360
    lut = np.sin(np.linspace(0.0, 2.0 * math.pi, n_lut, endpoint=False))
    comp.set_cogging_lut(lut)
    theta_m = 0.25
    diq1 = comp.step(0.0, 0.0, 0.5, theta_m)
    idx = int(theta_m / (2.0 * math.pi) * n_lut) % n_lut
    assert diq1 == pytest.approx(float(lut[idx]), rel=1.0e-9)


def test_cogging_lut_too_short_rejected() -> None:
    comp = RippleCompensator(RippleCompConfig())
    with pytest.raises(ValueError):
        comp.set_cogging_lut([0.1, 0.2])


# ---------------------------------------------------------------------------
# Runtime retune preserves matching integrator state
# ---------------------------------------------------------------------------
def test_update_config_preserves_matching_integrators(model: AnalyticalAFPM) -> None:
    omega_m = 20.0
    samp = 256
    t_elec = 2 * math.pi / (omega_m * model.p_pairs)
    dt = t_elec / samp
    cfg1 = RippleCompConfig(
        comps=[HarmonicCompConfig(order=6, pi=PIConfig(Ki=200.0, dt_s=dt))]
    )
    comp = RippleCompensator(cfg1)
    _ = _run_closed_loop(model, comp, t_ref=5.0, omega_m=omega_m, dt=dt, n_steps=4 * samp)
    state_before = comp.compensators[0].integrator_state()

    cfg2 = RippleCompConfig(
        comps=[HarmonicCompConfig(order=6, pi=PIConfig(Ki=400.0, dt_s=dt))]
    )
    comp.update_config(cfg2)
    state_after = comp.compensators[0].integrator_state()
    assert state_after == state_before


def test_update_config_drops_removed_orders_and_adds_new() -> None:
    cfg1 = RippleCompConfig(
        comps=[
            HarmonicCompConfig(order=6),
            HarmonicCompConfig(order=12),
        ]
    )
    comp = RippleCompensator(cfg1)
    cfg2 = RippleCompConfig(
        comps=[
            HarmonicCompConfig(order=6),
            HarmonicCompConfig(order=18),
        ]
    )
    comp.update_config(cfg2)
    orders = [c.order for c in comp.compensators]
    assert orders == [6, 18]
