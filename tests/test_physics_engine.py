"""Regression tests for the live AFPM physics engine.

The engine combines the FOC torque loop, the closed-form AFPM torque
plant and the rigid-body rotor integrator. These tests exercise the
pure :meth:`PhysicsEngine.step_for` API (no Qt event loop required)
to verify:

* the rotor accelerates from rest and tracks a torque reference,
* the torque loop drives :math:`T_{em}` close to :math:`T^*` at
  steady state,
* zero reference torque lets viscous drag bleed the speed down,
* parameter setters are honoured at runtime without resetting state.

A minimal :class:`QCoreApplication` is created at module scope so the
:class:`QObject` lifecycle in :class:`PhysicsEngine` is well-defined.
"""

from __future__ import annotations

import math
import sys

import pytest
from PySide6.QtCore import QCoreApplication

from afpm_studio.sim import PhysicsEngine


@pytest.fixture(scope="module")
def qapp():
    app = QCoreApplication.instance() or QCoreApplication(sys.argv)
    yield app


def _run(engine: PhysicsEngine, total_t: float, dt_ui: float = 0.005) -> None:
    """Advance the engine in UI-tick chunks for *total_t* seconds."""
    n = max(1, int(round(total_t / dt_ui)))
    for _ in range(n):
        engine.step_for(dt_ui)


def test_engine_default_state_is_zero(qapp) -> None:
    eng = PhysicsEngine(threaded=False)
    t, theta_m, omega, T_em, iq, T_ref = eng.state()
    assert t == 0.0
    assert theta_m == 0.0
    assert omega == 0.0
    assert T_em == 0.0
    assert iq == 0.0
    assert T_ref == pytest.approx(0.5, abs=1e-12)  # default operating point


def test_engine_spins_up_to_steady_state(qapp) -> None:
    """T_ref / B determines the no-load steady-state angular speed."""
    eng = PhysicsEngine(threaded=False)
    eng.set_torque_ref(1.0)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    eng.set_load_torque(0.0)
    # Mechanical time constant J/B = 0.2 s -> run 4 s (>> 5 tau) for steady state.
    _run(eng, total_t=4.0)
    _, _, omega, T_em, _, _ = eng.state()
    omega_target = 1.0 / 0.05  # 20 rad/s
    assert omega == pytest.approx(omega_target, rel=0.03)
    # T_em tracks T_ref tightly once at steady state.
    assert T_em == pytest.approx(1.0, abs=0.05)


def test_zero_torque_ref_lets_speed_decay(qapp) -> None:
    """Starting from a spinning state with T_ref=0, viscous drag bleeds omega."""
    eng = PhysicsEngine(threaded=False)
    eng.set_torque_ref(1.0)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    _run(eng, total_t=4.0)
    _, _, omega_spinning, _, _, _ = eng.state()
    assert omega_spinning > 5.0

    eng.set_torque_ref(0.0)
    _run(eng, total_t=4.0)
    _, _, omega_decayed, T_em, _, _ = eng.state()
    assert omega_decayed < 0.5 * omega_spinning, (
        f"viscous drag did not bleed speed: omega={omega_decayed:.3f}"
    )
    # At rest with T_ref=0, T_em is roughly zero modulo ripple.
    assert abs(T_em) < 0.3


def test_higher_load_torque_reduces_steady_speed(qapp) -> None:
    eng = PhysicsEngine(threaded=False)
    eng.set_torque_ref(1.0)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    eng.set_load_torque(0.0)
    _run(eng, total_t=4.0)
    _, _, omega_unloaded, _, _, _ = eng.state()

    eng.set_load_torque(0.5)
    _run(eng, total_t=4.0)
    _, _, omega_loaded, _, _, _ = eng.state()
    # Steady-state: omega = (T_ref - T_load) / B = (1 - 0.5)/0.05 = 10 rad/s
    assert omega_loaded == pytest.approx(10.0, rel=0.05)
    assert omega_loaded < omega_unloaded


def test_runtime_inertia_change_preserves_state(qapp) -> None:
    eng = PhysicsEngine(threaded=False)
    eng.set_torque_ref(1.0)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    _run(eng, total_t=2.0)
    snap_before = eng.state()
    eng.set_inertia(0.05)
    snap_after = eng.state()
    # Speed/angle/T_em snapshot is unchanged by the parameter swap itself.
    assert snap_after[1] == snap_before[1]
    assert snap_after[2] == snap_before[2]
    assert snap_after[3] == snap_before[3]


def test_theta_m_increases_monotonically_when_spinning(qapp) -> None:
    eng = PhysicsEngine(threaded=False)
    eng.set_torque_ref(0.8)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    _run(eng, total_t=2.0)
    _, theta_a, _, _, _, _ = eng.state()
    _run(eng, total_t=0.5)
    _, theta_b, _, _, _, _ = eng.state()
    assert theta_b > theta_a
    # And the magnitude is consistent with omega ~ 16 rad/s over 0.5 s.
    delta = theta_b - theta_a
    assert 5.0 < delta < 12.0, f"unexpected theta delta {delta:.2f} rad / 0.5 s"


def test_pole_pairs_change_updates_cogging_order(qapp) -> None:
    eng = PhysicsEngine(threaded=False)
    # internal model is accessed indirectly via behaviour; verify N_lcm path.
    eng.set_slot_count(36)
    eng.set_pole_pairs(6)
    assert eng._model.N_lcm == math.lcm(36, 12)  # noqa: SLF001
    eng.set_pole_pairs(8)
    assert eng._model.N_lcm == math.lcm(36, 16)  # noqa: SLF001


# ---------------------------------------------------------------------------
# Threaded-mode lifecycle
# ---------------------------------------------------------------------------
def test_threaded_engine_starts_emits_and_shuts_down_cleanly(qapp) -> None:
    """Construct on a worker thread, run briefly, shut down with no leak.

    Pumps the test thread's event loop with ``processEvents`` so the
    auto-queued :sig:`state_changed` deliveries land while the worker
    thread ticks.
    """
    from PySide6.QtCore import QThread

    eng = PhysicsEngine(threaded=True)
    assert eng._thread is not None              # noqa: SLF001
    assert eng._thread.isRunning()              # noqa: SLF001

    received: list[tuple[float, ...]] = []
    eng.state_changed.connect(lambda *args: received.append(args))

    eng.set_torque_ref(0.5)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    eng.start()

    # Let the worker tick for ~250 ms while we pump the main-thread queue
    # so queued emissions of state_changed land in `received`.
    for _ in range(25):
        QThread.msleep(10)
        qapp.processEvents()

    eng.stop()
    # Final processEvents to drain any pending stop-side reset emission.
    qapp.processEvents()
    eng.shutdown()

    assert not eng._thread.isRunning()          # noqa: SLF001
    # Worker should have ticked at least a couple of times (33 ms cadence).
    tick_events = [s for s in received if s[0] > 0.0]
    assert len(tick_events) >= 2, (
        f"expected >= 2 ticks while running; got {len(tick_events)}: {tick_events[:3]}"
    )


def test_threaded_engine_shutdown_is_idempotent(qapp) -> None:
    eng = PhysicsEngine(threaded=True)
    eng.shutdown()
    eng.shutdown()  # must not raise on a dead thread
    assert eng._thread is not None and not eng._thread.isRunning()  # noqa: SLF001


# ---------------------------------------------------------------------------
# Diagnostics integration: losses + thermal + dq inductance
# ---------------------------------------------------------------------------
def test_loss_snapshot_populated_after_step(qapp) -> None:
    from afpm_studio.geometry import AFPMConfig

    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig())
    eng.set_torque_ref(1.0)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    for _ in range(50):
        eng.step_for(0.01)  # 50 × 10 ms = 500 ms
    P_cu, P_fe, P_mag, eta = eng.loss_snapshot()
    # All loss terms non-negative; eta in [0, 1]
    assert P_cu >= 0
    assert P_fe >= 0
    assert P_mag >= 0
    assert 0.0 <= eta <= 1.0
    # Spinning + non-zero torque -> something must dissipate.
    assert P_cu + P_fe > 0


def test_thermal_state_warms_during_run(qapp) -> None:
    """Running must heat the LPTN above ambient. 60 s is below the
    thermal time constant (τ_iron > 1000 s for this geometry), so we
    only check the iron node — its lumped capacitance is largest and
    rise is the most distinguishable from numerical noise."""
    from afpm_studio.geometry import AFPMConfig

    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig())
    eng.set_torque_ref(2.0)
    eng.set_inertia(0.01)
    eng.set_viscous(0.05)
    # Forward 60 s of physics in 33 ms outer-tick chunks.
    for _ in range(int(60 / 0.033)):
        eng.step_for(0.033)
    state = eng.thermal_state()
    # Iron node receives both iron loss and conducted winding heat;
    # it should rise visibly even on this short timescale.
    assert state.T_iron > state.T_ambient + 0.05
    # All nodes at least at ambient.
    assert state.T_winding >= state.T_ambient
    assert state.T_magnet >= state.T_ambient


def test_dq_inductance_populated_from_apply_geometry(qapp) -> None:
    from afpm_studio.geometry import AFPMConfig

    eng = PhysicsEngine(threaded=False)
    eng.apply_geometry(AFPMConfig())
    assert eng._L_d_total > 0  # noqa: SLF001
    assert eng._L_q_total > 0  # noqa: SLF001
    # Saliency: L_q >= L_d (default 5 % saliency)
    assert eng._L_q_total >= eng._L_d_total - 1.0e-9  # noqa: SLF001
