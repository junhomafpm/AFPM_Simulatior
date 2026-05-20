"""Background worker for the FEM cross-check.

The magpylib + image-method solve takes 5-15 s. Running it on the Qt
main thread would freeze the UI for that whole window — unacceptable
for an IEEE-grade interactive tool. We move the solver onto a worker
:class:`QThread`; **all GUI calls go through a main-thread
orchestrator** (canonical Qt cross-thread pattern) so signal-slot
dispatch always resolves to the main thread.

Lambdas have no thread affinity in PySide6, so connecting a worker
signal to a plain Python callable with ``Qt.QueuedConnection`` can
silently dispatch into the worker thread and crash with NSException
on macOS when the callback touches an :class:`QWidget`. The fix is to
host the callbacks on a :class:`QObject` whose ``thread()`` is the
main UI thread; ``QueuedConnection`` then routes correctly.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from ..fem.airgap_solver import (
    AirgapFieldResult,
    RZFluxGrid,
    ThetaZFluxGrid,
    airgap_field_profile,
    compute_rz_flux_grid,
    compute_thetaz_flux_grid,
    lambda_pm_from_fem,
)
from ..geometry import AFPMConfig, Topology
from ..sim.flux_linkage import airgap_flux_density_peak, estimate_lambda_pm


class FEMWorker(QObject):
    """Heavy FEM call. Lives on a dedicated worker thread."""

    progress = Signal(str, float)
    # finished payload:
    #   (AirgapFieldResult, RZFluxGrid, ThetaZFluxGrid,
    #    lam_fem, lam_an, B_an, elapsed_s)
    finished = Signal(object, object, object, float, float, float, float)
    failed = Signal(str)

    def __init__(self, cfg: AFPMConfig, iq_snapshot: float = 0.0) -> None:
        super().__init__()
        self._cfg = cfg
        self._iq = iq_snapshot

    @Slot()
    def run(self) -> None:
        import time

        try:
            t0 = time.time()
            self.progress.emit("Building magnet collection…", 0.10)
            include_iron = self._cfg.topology != Topology.CORELESS

            self.progress.emit(
                "Computing B-field at airgap centerline "
                "(this is the slow step)…", 0.30,
            )
            result = airgap_field_profile(
                self._cfg, n_theta=120, n_ang_per_pole=16, n_rad=4,
                include_images=include_iron,
            )

            self.progress.emit("Computing λ_PM via Fourier decomp…", 0.65)
            lam_fem = lambda_pm_from_fem(
                self._cfg, n_theta=120, n_ang_per_pole=16, n_rad=4,
            )

            self.progress.emit("Sampling r-z flux-line grid…", 0.70)
            rz = compute_rz_flux_grid(
                self._cfg, include_images=include_iron,
            )

            self.progress.emit(
                f"Sampling θ-z grid (Opera-style, iq={self._iq:.2f} A)…", 0.85)
            thetaz = compute_thetaz_flux_grid(
                self._cfg, iq=self._iq, include_images=include_iron,
            )

            self.progress.emit("Collecting analytical baselines…", 0.97)
            lam_an = estimate_lambda_pm(self._cfg)
            B_an = airgap_flux_density_peak(self._cfg)

            self.progress.emit("Done.", 1.00)
            self.finished.emit(
                result, rz, thetaz,
                lam_fem, lam_an, B_an, time.time() - t0,
            )
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _FEMOrchestrator(QObject):
    """Main-thread receiver for all GUI calls. PySide routes worker
    signals to its slots via ``Qt.AutoConnection``-detected queued
    delivery, so :class:`QProgressDialog` is only ever touched on the
    main thread.

    The orchestrator is parented to the main window so it is freed
    after the worker thread is cleaned up.
    """

    # Re-fired when the worker is fully torn down (thread joined).
    # Payload:
    #   (AirgapFieldResult, RZFluxGrid, ThetaZFluxGrid,
    #    lam_fem, lam_an, B_an, elapsed)
    done = Signal(object, object, object, float, float, float, float)
    fail = Signal(str)

    def __init__(self, parent, dlg, thread: QThread):
        super().__init__(parent)
        self._dlg = dlg
        self._thread = thread

    @Slot(str, float)
    def on_progress(self, stage: str, frac: float) -> None:
        self._dlg.setLabelText(stage)
        self._dlg.setValue(int(frac * 100))

    @Slot(object, object, object, float, float, float, float)
    def on_finished(self, result, rz, thetaz, lam_fem, lam_an, B_an, elapsed) -> None:
        self._cleanup()
        self.done.emit(result, rz, thetaz, lam_fem, lam_an, B_an, elapsed)

    @Slot(str)
    def on_failed(self, msg: str) -> None:
        self._cleanup()
        self.fail.emit(msg)

    def _cleanup(self) -> None:
        self._dlg.close()
        self._dlg.deleteLater()
        self._thread.quit()
        self._thread.wait()
        # Defer destruction so we don't kill the QObject mid-signal.
        self._thread.deleteLater()


def run_fem_in_background(
    cfg: AFPMConfig, parent_widget,
    on_done, on_fail, *,
    iq_snapshot: float = 0.0,
) -> tuple[QThread, FEMWorker, _FEMOrchestrator]:
    """Spin up a worker thread + a main-thread orchestrator.

    Returns (thread, worker, orchestrator). The caller must hold a
    reference to all three until the work is done — otherwise PySide
    garbage-collects them mid-run and the worker silently dies.
    """
    from PySide6.QtWidgets import QProgressDialog

    thread = QThread(parent_widget)
    worker = FEMWorker(cfg, iq_snapshot=iq_snapshot)
    worker.moveToThread(thread)

    dlg = QProgressDialog(
        "Starting FEM…", "Cancel", 0, 100, parent_widget,
    )
    dlg.setWindowTitle("FEM Cross-check")
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    dlg.setValue(0)

    orch = _FEMOrchestrator(parent_widget, dlg, thread)

    # Worker -> orchestrator slots (queued because they live on
    # different threads). PySide6's auto-connection notices the thread
    # mismatch and queues the dispatch onto the orchestrator's main-
    # thread event loop.
    worker.progress.connect(orch.on_progress, type=Qt.ConnectionType.QueuedConnection)
    worker.finished.connect(orch.on_finished, type=Qt.ConnectionType.QueuedConnection)
    worker.failed.connect(orch.on_failed, type=Qt.ConnectionType.QueuedConnection)

    # Worker self-destructs once the QThread is finished, releasing
    # the magpylib Collection (and the cuboid array tied to it) for
    # immediate GC instead of waiting for Python's cycle collector.
    thread.finished.connect(worker.deleteLater)

    # Orchestrator -> caller user-land callbacks. Same-thread (main),
    # so direct connection is fine.
    orch.done.connect(on_done)
    orch.fail.connect(on_fail)

    thread.started.connect(worker.run)
    thread.start()
    return thread, worker, orch
