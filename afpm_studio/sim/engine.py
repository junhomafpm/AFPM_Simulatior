"""Real-time AFPM physics engine.

Glues three subsystems into one stepper:

* :class:`~afpm_studio.sim.AnalyticalAFPM` -- closed-form torque plant
  (until Step 5's Maxwell-stress FEM lands).
* :class:`~afpm_studio.circuit.controller.foc.TorqueLoop` -- FOC outer
  torque PI + optional harmonic ripple compensator.
* :class:`~afpm_studio.sim.RotorMechanical` -- :math:`J\\dot\\omega =
  T_{em} - T_{load} - B_{visc}\\omega`.

Sample-by-sample, for sub-step :math:`k`:

1. :math:`\\theta_{e,k} = p\\,\\theta_{m,k}`
2. :math:`T_{em,k} = T_e(i_{q,k}, \\theta_{e,k}, \\theta_{m,k})`
3. :math:`i_{q,k+1} = \\mathrm{TorqueLoop}.step(T^*, T_{em,k},
   \\theta_{e,k}, \\theta_{m,k})`
4. :math:`\\omega_{k+1} = \\omega_k + \\dot\\omega(T_{em,k},
   \\omega_k)\\,\\Delta t_{sub}` (forward Euler)
5. :math:`\\theta_{m,k+1} = \\theta_{m,k} + \\omega_{k+1}\\,
   \\Delta t_{sub}`

Threading model
---------------
By default the engine spawns a dedicated :class:`QThread` and migrates
itself onto it (``moveToThread``). A :class:`QTimer` created inside the
worker thread paces :meth:`_tick` at the UI rate; ``timeout`` events
therefore fire on the worker thread, keeping the GUI thread free for
rendering and parameter editing.

* **Control** (UI -> engine): :meth:`start`, :meth:`pause`,
  :meth:`stop` simply emit internal request signals. Qt's
  :data:`Qt.AutoConnection` resolves them to queued dispatch when sender
  and receiver are on different threads, so the underlying ``_do_*``
  slots execute inside the engine's thread.
* **State** (engine -> UI): :sig:`state_changed` is emitted from the
  worker thread; receivers (MainWindow, viewport, scope) live on the
  main thread, so the connection is auto-queued.
* **Parameter setters** (UI -> engine state): plain attribute writes.
  CPython's GIL makes scalar (int / float / bool) writes atomic, which
  is enough for the runtime knobs the engine exposes. Multi-variable
  updates (e.g. :meth:`set_pole_pairs` triggers :meth:`_refresh_cogging_order`)
  may produce a one-tick inconsistency window that the controller self-
  corrects on the next sample -- acceptable for engineering
  visualisation.
* **Shutdown**: :meth:`shutdown` must be called from the main thread
  before app exit. It stops the timer, quits the worker event loop,
  and joins the thread.

Pure stepping
-------------
:meth:`step_for` is a synchronous, thread-agnostic API used by pytest.
Tests construct the engine with ``threaded=False`` so all integration
happens in the test thread.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot

from afpm_studio.circuit.controller.foc import (
    PI,
    HarmonicComp,
    RippleCompensator,
    TorqueLoop,
)

from .mechanical import RotorMechanical
from .torque_model import AnalyticalAFPM

# Physics sub-step. 10 kHz is comfortable for the analytical plant and
# leaves headroom for Step 5's FEM (which will be batched at a much
# coarser cadence).
DT_PHYS: float = 1.0e-4

# Default UI emit cadence (ms). 30 Hz matches the scope plot redraw.
UI_TICK_MS: int = 33

# Worker-thread join timeout (ms) used by :meth:`PhysicsEngine.shutdown`.
SHUTDOWN_TIMEOUT_MS: int = 2000


class PhysicsEngine(QObject):
    """Owns sim state; emits :sig:`state_changed` at the UI tick rate.

    Signals
    -------
    state_changed : (t, theta_m, omega_m, T_em, iq, T_ref)
        SI units (radians, rad/s, N.m, A, N.m). Emitted at the worker
        thread's tick rate; cross-thread receivers see queued
        deliveries.
    """

    state_changed = Signal(float, float, float, float, float, float)

    # Internal control signals -- emit from any thread, slots dispatched
    # via Qt.AutoConnection (queued cross-thread).
    _start_req = Signal()
    _pause_req = Signal()
    _stop_req = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        threaded: bool = True,
    ) -> None:
        super().__init__(parent)
        self._model = AnalyticalAFPM()
        self._mech = RotorMechanical()

        # Outer torque PI tuned for the analytical plant
        # (Kp*Kt = 0.48 well under 1 for one-sample-delay stability).
        torque_pi = PI(Kp=0.5, Ki=100.0, dt=DT_PHYS, out_limit=200.0)
        # Ripple compensator wired by default; disable via set_ripple_enabled.
        ripple = RippleCompensator(
            comps=[
                HarmonicComp(order=6,  Kp=0.0, Ki=400.0, dt=DT_PHYS),
                HarmonicComp(order=12, Kp=0.0, Ki=300.0, dt=DT_PHYS),
            ],
            enabled=False,  # start OFF; user enables via UI
        )
        self._loop = TorqueLoop(torque_pi=torque_pi, ripple=ripple, iq_limit=200.0)

        # State.
        self._t: float = 0.0
        self._theta_m: float = 0.0
        self._omega: float = 0.0
        self._iq: float = 0.0
        self._T_em: float = 0.0
        self._T_ref: float = 0.5  # default operating torque [N.m]

        self._running: bool = False
        self._timer: QTimer | None = None

        # Control-signal wiring. AutoConnection resolves cross-thread to queued.
        self._start_req.connect(self._do_start)
        self._pause_req.connect(self._do_pause)
        self._stop_req.connect(self._do_stop)

        # Threading setup.
        if threaded:
            self._thread: QThread | None = QThread()
            self._thread.setObjectName("AFPM-Physics")
            self.moveToThread(self._thread)
            self._thread.started.connect(self._on_thread_started)
            self._thread.start()
        else:
            self._thread = None
            self._on_thread_started()

    # ------------------------------------------------------------------
    # Public API (thread-safe -- emits queued requests / atomic writes)
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Resume time advancement. Idempotent."""
        self._start_req.emit()

    def pause(self) -> None:
        """Freeze the integrator (state preserved). Idempotent."""
        self._pause_req.emit()

    def stop(self) -> None:
        """Pause + reset state to zero."""
        self._stop_req.emit()

    def shutdown(self) -> None:
        """Tear down the worker thread. Call from main thread before exit.

        Idempotent. In single-threaded mode (``threaded=False``) this
        simply stops the timer synchronously.
        """
        if self._thread is None:
            self._do_stop()
            return
        if self._thread.isRunning():
            self._stop_req.emit()
            self._thread.quit()
            self._thread.wait(SHUTDOWN_TIMEOUT_MS)

    @property
    def is_running(self) -> bool:
        return (
            self._running
            and self._timer is not None
            and self._timer.isActive()
        )

    def state(self) -> tuple[float, float, float, float, float, float]:
        """Snapshot: (t, theta_m, omega_m, T_em, iq, T_ref)."""
        return (
            self._t, self._theta_m, self._omega,
            self._T_em, self._iq, self._T_ref,
        )

    def reset(self) -> None:
        """Zero all state. Re-emits an idle :sig:`state_changed`."""
        self._t = 0.0
        self._theta_m = 0.0
        self._omega = 0.0
        self._iq = 0.0
        self._T_em = 0.0
        self._loop.reset()
        self.state_changed.emit(0.0, 0.0, 0.0, 0.0, 0.0, self._T_ref)

    # ------------------------------------------------------------------
    # Parameter setters (UI -> engine state). See module docstring for
    # the GIL-based thread-safety rationale.
    # ------------------------------------------------------------------
    def set_torque_ref(self, T_ref: float) -> None:
        self._T_ref = float(T_ref)

    def set_load_torque(self, T_load: float) -> None:
        self._mech.T_load = float(T_load)

    def set_inertia(self, J: float) -> None:
        self._mech.J = max(1.0e-6, float(J))

    def set_viscous(self, B: float) -> None:
        self._mech.B_visc = max(0.0, float(B))

    def set_pole_pairs(self, p: float) -> None:
        new_p = max(1, int(round(p)))
        if new_p != self._model.p:
            self._model.p = new_p
            self._refresh_cogging_order()

    def set_slot_count(self, Q_s: float) -> None:
        # Q_s influences only the cogging order N_lcm.
        self._slot_count_cached = max(3, int(round(Q_s)))
        self._refresh_cogging_order()

    def set_lambda_pm(self, lam: float) -> None:
        self._model.lambda_pm = max(0.0, float(lam))

    def set_cogging_amp(self, T_cog: float) -> None:
        self._model.T_cog_amp = float(T_cog)

    def set_h6_ratio(self, a6: float) -> None:
        self._model.h6_ratio = float(a6)

    def set_h12_ratio(self, a12: float) -> None:
        self._model.h12_ratio = float(a12)

    def set_ripple_enabled(self, on: bool) -> None:
        if self._loop.ripple is not None:
            self._loop.ripple.enabled = bool(on)

    # ------------------------------------------------------------------
    # Pure stepper (callable from any thread, synchronous)
    # ------------------------------------------------------------------
    def step_for(self, dt_target: float) -> None:
        """Advance physics by *dt_target* seconds, sub-stepping at DT_PHYS."""
        n_sub = max(1, int(round(dt_target / DT_PHYS)))
        sub_dt = dt_target / n_sub
        for _ in range(n_sub):
            theta_e = self._theta_m * self._model.p
            T_em = self._model.torque(self._iq, theta_e, self._theta_m)
            new_iq = self._loop.step(self._T_ref, T_em, theta_e, self._theta_m)
            domega = self._mech.domega_dt(T_em, self._omega) * sub_dt
            self._omega += domega
            self._theta_m += self._omega * sub_dt
            self._iq = new_iq
            self._t += sub_dt
        self._T_em = T_em

    # ------------------------------------------------------------------
    # Internal -- slots run on the engine's thread
    # ------------------------------------------------------------------
    _slot_count_cached: int = 24

    def _refresh_cogging_order(self) -> None:
        self._model.N_lcm = math.lcm(
            self._slot_count_cached, 2 * self._model.p
        )

    @Slot()
    def _on_thread_started(self) -> None:
        """Create the QTimer inside the worker thread so timeouts fire there."""
        self._timer = QTimer()
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(UI_TICK_MS)
        self._timer.timeout.connect(self._tick)

    @Slot()
    def _do_start(self) -> None:
        self._running = True
        if self._timer is not None and not self._timer.isActive():
            self._timer.start()

    @Slot()
    def _do_pause(self) -> None:
        self._running = False

    @Slot()
    def _do_stop(self) -> None:
        self._running = False
        if self._timer is not None:
            self._timer.stop()
        self.reset()

    @Slot()
    def _tick(self) -> None:
        if not self._running or self._timer is None:
            return
        self.step_for(self._timer.interval() / 1000.0)
        self.state_changed.emit(
            self._t, self._theta_m, self._omega,
            self._T_em, self._iq, self._T_ref,
        )
