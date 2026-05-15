"""Regression tests for the FOC torque-ripple compensator.

Uses the analytical AFPM fixture (no FEM), so each test runs in
milliseconds. Spec'd cases:

1. PI anti-windup integrator holds under sustained saturation
   (``clamp`` mode for exact steady-state value).
2. Baseline ripple spectrum matches the analytical model.
3. Compensator attenuates the 6th and 12th harmonics by >= 30 dB.
4. Mean torque is preserved when the compensator is engaged.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from afpm_studio.circuit.controller.foc import (
    PI,
    HarmonicComp,
    RippleCompensator,
    TorqueLoop,
)
from tests.analytical.afpm_torque_model import AnalyticalAFPM

# ---------------------------------------------------------------------------
# Simulation parameters shared across cases 2-4.
# ---------------------------------------------------------------------------
DT = 1.0e-5
T_REF = 2.0
OMEGA_M = 100.0  # rad/s mechanical
T_END = 0.4
N_STEPS = int(round(T_END / DT))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _amplitude_at_order(
    signal: np.ndarray, dt: float, omega_e: float, order: int
) -> float:
    """Single-bin amplitude of the *order*-th electrical harmonic.

    Truncates *signal* to an integer number of electrical periods so the
    FFT lands on the requested bin exactly.
    """
    f_elec = omega_e / (2.0 * math.pi)
    samples_per_period = int(round(1.0 / (f_elec * dt)))
    n_periods = signal.size // samples_per_period
    if n_periods < 2:
        raise ValueError("Need at least two electrical periods of data.")
    n = n_periods * samples_per_period
    s = signal[-n:] - signal[-n:].mean()
    spec = np.fft.rfft(s)
    k = n_periods * order
    if k >= spec.size:
        raise ValueError("Requested order is beyond Nyquist.")
    return 2.0 * abs(spec[k]) / n


def _build_torque_loop(
    enabled_ripple: bool, cogging_lut: np.ndarray | None = None
) -> TorqueLoop:
    """Outer torque PI + (optional) ripple bank.

    Outer-PI gains are sized for plant Kt ~ 0.96 and dt=1e-5:
    Kp*Kt = 0.48 (well under 1 for one-sample-delay stability),
    Ki*dt = 1e-3 (forward-Euler safe).
    """
    torque_pi = PI(Kp=0.5, Ki=100.0, dt=DT, out_limit=200.0)
    if not enabled_ripple:
        return TorqueLoop(torque_pi=torque_pi, ripple=None, iq_limit=200.0)
    ripple = RippleCompensator(
        comps=[
            HarmonicComp(order=6,  Kp=0.0, Ki=400.0, dt=DT),
            HarmonicComp(order=12, Kp=0.0, Ki=300.0, dt=DT),
        ],
        cogging_lut=cogging_lut,
        enabled=True,
    )
    return TorqueLoop(torque_pi=torque_pi, ripple=ripple, iq_limit=200.0)


def _simulate(
    model: AnalyticalAFPM,
    loop: TorqueLoop,
    t_ref: float = T_REF,
    omega_m: float = OMEGA_M,
    dt: float = DT,
    n_steps: int = N_STEPS,
) -> tuple[np.ndarray, np.ndarray]:
    """Run a closed-loop sim against the analytical model.

    Returns
    -------
    t_log, T_log : np.ndarray
        Sample time vector and instantaneous torque trace.
    """
    omega_e = omega_m * model.p
    iq = 0.0
    theta_m = 0.0
    T_log = np.empty(n_steps, dtype=float)
    t_log = np.empty(n_steps, dtype=float)
    for k in range(n_steps):
        theta_e = theta_m * model.p
        T_meas = model.torque(iq, theta_e, theta_m)
        iq = loop.step(t_ref, T_meas, theta_e, theta_m)
        T_log[k] = T_meas
        t_log[k] = k * dt
        theta_m += omega_m * dt
    return t_log, T_log, omega_e  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Test 1: anti-windup
# ---------------------------------------------------------------------------
def test_pi_anti_windup_holds_under_saturation() -> None:
    pi = PI(Kp=1.0, Ki=100.0, dt=1.0e-4, out_limit=1.0, anti_windup="clamp")
    for _ in range(10_000):
        pi.step(10.0)
    # Steady state in clamp mode: integ = out_limit - Kp*e = 1 - 10 = -9.
    assert pi.integ == pytest.approx(1.0 - 1.0 * 10.0, abs=1.0e-6)
    assert pi.last_u == pytest.approx(1.0, abs=1.0e-9)


def test_pi_anti_windup_backcalc_also_bounded() -> None:
    pi = PI(Kp=1.0, Ki=100.0, dt=1.0e-4, out_limit=1.0, anti_windup="backcalc")
    for _ in range(20_000):
        pi.step(10.0)
    # backcalc settles at integ = u_sat - Kp*e + Ki*e*dt = -9 + 0.1 = -8.9.
    assert pi.integ == pytest.approx(-8.9, abs=1.0e-3)
    assert abs(pi.last_u) <= 1.0 + 1.0e-9


# ---------------------------------------------------------------------------
# Test 2: baseline plant ripple
# ---------------------------------------------------------------------------
def test_baseline_ripple_spectrum_matches_model() -> None:
    model = AnalyticalAFPM(T_cog_amp=0.0)  # disable cogging for this case
    loop = _build_torque_loop(enabled_ripple=False)
    _, T_log, omega_e = _simulate(model, loop)

    steady = T_log[-int(0.75 * N_STEPS):]
    a6 = _amplitude_at_order(steady, DT, omega_e, 6)
    a12 = _amplitude_at_order(steady, DT, omega_e, 12)

    expected6 = T_REF * model.h6_ratio
    expected12 = T_REF * model.h12_ratio
    # Loose: the outer PI itself does some attenuation at low order.
    assert 0.3 * expected6 < a6 < 1.5 * expected6
    assert 0.3 * expected12 < a12 < 1.5 * expected12


# ---------------------------------------------------------------------------
# Test 3: harmonic attenuation
# ---------------------------------------------------------------------------
def test_compensator_suppresses_6th_and_12th_harmonics() -> None:
    model = AnalyticalAFPM(T_cog_amp=0.0)

    loop_off = _build_torque_loop(enabled_ripple=False)
    _, T_off, omega_e = _simulate(model, loop_off)

    loop_on = _build_torque_loop(enabled_ripple=True)
    _, T_on, _ = _simulate(model, loop_on)

    steady_off = T_off[-int(0.75 * N_STEPS):]
    steady_on = T_on[-int(0.75 * N_STEPS):]

    a6_off = _amplitude_at_order(steady_off, DT, omega_e, 6)
    a6_on = _amplitude_at_order(steady_on, DT, omega_e, 6)
    a12_off = _amplitude_at_order(steady_off, DT, omega_e, 12)
    a12_on = _amplitude_at_order(steady_on, DT, omega_e, 12)

    db30 = 10 ** (-30.0 / 20.0)
    assert a6_on < a6_off * db30, f"6th attenuation insufficient: {a6_on/a6_off:.3e}"
    assert a12_on < a12_off * db30, f"12th attenuation insufficient: {a12_on/a12_off:.3e}"


# ---------------------------------------------------------------------------
# Test 4: mean torque preserved
# ---------------------------------------------------------------------------
def test_average_torque_preserved_with_compensator() -> None:
    model = AnalyticalAFPM(T_cog_amp=0.0)
    loop_on = _build_torque_loop(enabled_ripple=True)
    _, T_log, _ = _simulate(model, loop_on)
    steady = T_log[-int(0.75 * N_STEPS):]
    assert steady.mean() == pytest.approx(T_REF, rel=0.02)
