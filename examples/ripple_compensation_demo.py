"""Compare instantaneous AFPM torque OFF vs ON with the ripple compensator.

Runs two identical closed-loop sims against the analytical AFPM torque
fixture -- one with :class:`RippleCompensator` disabled, one enabled --
then plots a 2x2 figure and prints peak-to-peak ripple reduction to
stdout.

Layout
------
* ``(0,0)`` last 50 ms torque trace, OFF + ON + :math:`T_\\mathrm{ref}`
* ``(0,1)`` FFT vs electrical-harmonic order, log y, with 6/12 guides
* ``(1,0)`` full-window torque trace (both)
* ``(1,1)`` parameter summary + p-p ripple metrics

The figure is saved next to this script as
``ripple_compensation_demo.png``. Run with ``python -m
examples.ripple_compensation_demo`` or directly.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import matplotlib
import numpy as np

# Headless-safe backend so the demo runs in CI / over SSH.
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Allow `python examples/ripple_compensation_demo.py` from the repo root.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from afpm_studio.circuit.controller.foc import (  # noqa: E402
    PI,
    HarmonicComp,
    RippleCompensator,
    TorqueLoop,
)
from tests.analytical.afpm_torque_model import AnalyticalAFPM  # noqa: E402

# ---------------------------------------------------------------------------
DT = 1.0e-5
T_REF = 2.0
OMEGA_M = 100.0
T_END = 0.4
N_STEPS = int(round(T_END / DT))


def _build_loop(enable_ripple: bool) -> TorqueLoop:
    pi = PI(Kp=0.5, Ki=100.0, dt=DT, out_limit=200.0)
    if not enable_ripple:
        return TorqueLoop(torque_pi=pi, ripple=None, iq_limit=200.0)
    rip = RippleCompensator(
        comps=[
            HarmonicComp(order=6,  Kp=0.0, Ki=400.0, dt=DT),
            HarmonicComp(order=12, Kp=0.0, Ki=300.0, dt=DT),
        ],
        enabled=True,
    )
    return TorqueLoop(torque_pi=pi, ripple=rip, iq_limit=200.0)


def _simulate(model: AnalyticalAFPM, loop: TorqueLoop) -> np.ndarray:
    iq = 0.0
    theta_m = 0.0
    T = np.empty(N_STEPS, dtype=float)
    for k in range(N_STEPS):
        theta_e = theta_m * model.p
        T_meas = model.torque(iq, theta_e, theta_m)
        iq = loop.step(T_REF, T_meas, theta_e, theta_m)
        T[k] = T_meas
        theta_m += OMEGA_M * DT
    return T


def _amp_at_order(signal: np.ndarray, omega_e: float, order: int) -> float:
    f_e = omega_e / (2.0 * math.pi)
    samples_per_period = int(round(1.0 / (f_e * DT)))
    n_periods = signal.size // samples_per_period
    n = n_periods * samples_per_period
    s = signal[-n:] - signal[-n:].mean()
    spec = np.fft.rfft(s)
    return 2.0 * abs(spec[n_periods * order]) / n


def _spectrum_by_order(signal: np.ndarray, omega_e: float, max_order: int) -> tuple[np.ndarray, np.ndarray]:
    orders = np.arange(0, max_order + 1)
    amps = np.array([_amp_at_order(signal, omega_e, int(o)) if o > 0 else float(signal.mean())
                     for o in orders])
    return orders, amps


def main() -> int:
    model = AnalyticalAFPM(p=8, lambda_pm=0.08, h6_ratio=0.04, h12_ratio=0.015,
                            T_cog_amp=0.0)
    omega_e = OMEGA_M * model.p

    T_off = _simulate(model, _build_loop(enable_ripple=False))
    T_on = _simulate(model, _build_loop(enable_ripple=True))

    # Steady-state metrics from the last 75 % of each run.
    cut = int(0.25 * N_STEPS)
    pp_off = float(np.ptp(T_off[cut:]))
    pp_on = float(np.ptp(T_on[cut:]))
    pp_off_pct = pp_off / T_REF * 100.0
    pp_on_pct = pp_on / T_REF * 100.0
    reduction = pp_off / pp_on if pp_on > 0 else float("inf")

    print(
        f"OFF p-p = {pp_off_pct:.2f} %, "
        f"ON p-p = {pp_on_pct:.2f} %, "
        f"reduction = {reduction:.2f}x"
    )

    # ----- plot ----------------------------------------------------------
    t = np.arange(N_STEPS) * DT
    last_50ms = slice(N_STEPS - int(0.05 / DT), N_STEPS)

    fig, axes = plt.subplots(2, 2, figsize=(11, 7))
    fig.suptitle("AFPM torque ripple: compensator OFF vs ON", fontsize=12)

    ax = axes[0, 0]
    ax.plot(t[last_50ms] * 1e3, T_off[last_50ms], label="OFF", color="#c0392b", lw=1.0)
    ax.plot(t[last_50ms] * 1e3, T_on[last_50ms], label="ON", color="#2980b9", lw=1.0)
    ax.axhline(T_REF, color="k", ls=":", lw=0.8, label="T_ref")
    ax.set_xlabel("t [ms]")
    ax.set_ylabel("T_e [N.m]")
    ax.set_title("Last 50 ms (steady state)")
    ax.legend(loc="lower right", fontsize=8)
    ax.grid(True, alpha=0.3)

    ax = axes[0, 1]
    orders, amp_off = _spectrum_by_order(T_off[cut:], omega_e, max_order=24)
    _, amp_on = _spectrum_by_order(T_on[cut:], omega_e, max_order=24)
    ax.stem(orders, amp_off, linefmt="C3-", markerfmt="C3o", basefmt=" ", label="OFF")
    ax.stem(orders, amp_on, linefmt="C0-", markerfmt="C0o", basefmt=" ", label="ON")
    ax.set_yscale("log")
    ax.set_xlabel("Electrical harmonic order")
    ax.set_ylabel("Amplitude [N.m]")
    ax.set_title("Torque FFT")
    ax.axvline(6, color="gray", ls=":", lw=0.6)
    ax.axvline(12, color="gray", ls=":", lw=0.6)
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True, alpha=0.3, which="both")

    ax = axes[1, 0]
    ax.plot(t * 1e3, T_off, color="#c0392b", lw=0.5, alpha=0.7, label="OFF")
    ax.plot(t * 1e3, T_on, color="#2980b9", lw=0.5, alpha=0.7, label="ON")
    ax.axhline(T_REF, color="k", ls=":", lw=0.8)
    ax.set_xlabel("t [ms]")
    ax.set_ylabel("T_e [N.m]")
    ax.set_title("Full simulation window")
    ax.legend(loc="lower right", fontsize=8)
    ax.grid(True, alpha=0.3)

    ax = axes[1, 1]
    ax.axis("off")
    summary = (
        f"AFPM analytical fixture\n"
        f"  pole pairs p     = {model.p}\n"
        f"  lambda_PM        = {model.lambda_pm} Wb\n"
        f"  h6 ratio         = {model.h6_ratio}\n"
        f"  h12 ratio        = {model.h12_ratio}\n"
        f"  T_cog amplitude  = {model.T_cog_amp} N.m\n"
        f"  N_lcm (cogging)  = {model.N_lcm}\n\n"
        f"Operating point\n"
        f"  T_ref            = {T_REF} N.m\n"
        f"  omega_m          = {OMEGA_M} rad/s\n"
        f"  dt               = {DT*1e6:.1f} us\n"
        f"  t_end            = {T_END*1e3:.0f} ms\n\n"
        f"Ripple metrics (steady, last 75 %)\n"
        f"  p-p OFF          = {pp_off_pct:.2f} %\n"
        f"  p-p ON           = {pp_on_pct:.2f} %\n"
        f"  reduction        = {reduction:.2f}x"
    )
    ax.text(0.02, 0.98, summary, family="monospace", fontsize=9,
            va="top", ha="left", transform=ax.transAxes)

    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.96))
    out = Path(__file__).resolve().parent / "ripple_compensation_demo.png"
    fig.savefig(out, dpi=120)
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
