"""Top-level Qt main window for AFPM-Studio."""

from __future__ import annotations

import math
from pathlib import Path

from loguru import logger
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStatusBar,
    QToolBar,
    QWidget,
)

from .. import __version__
from ..geometry import Topology, build_geometry
from ..io import load_preset, save_preset
from ..logging_config import attach_qt_sink
from ..sim import PhysicsEngine
from .parameter_tree import ParameterTreeDock
from .scope_panel import ScopePanelDock
from .viewport import ViewportWidget

_RAD_TO_DEG = 180.0 / math.pi
_RAD_S_TO_RPM = 60.0 / (2.0 * math.pi)


# Map parameter-tree slash-paths -> PhysicsEngine setter method names.
# Editing any of these in the tree retunes the live simulation.
_ENGINE_SETTERS: dict[str, str] = {
    "Geometry/Pole pairs p":           "set_pole_pairs",
    "Geometry/Slot count Q_s":         "set_slot_count",
    "Magnet/lambda_PM":                "set_lambda_pm",
    "Magnet/T_cog amplitude":          "set_cogging_amp",
    "Magnet/h6 ratio":                 "set_h6_ratio",
    "Magnet/h12 ratio":                "set_h12_ratio",
    "Drive/T_ref":                     "set_torque_ref",
    "Drive/T_load":                    "set_load_torque",
    "Drive/J inertia":                 "set_inertia",
    "Drive/B_visc":                    "set_viscous",
}


class MainWindow(QMainWindow):
    """Top-level window. Owns docks, toolbar, status bar, viewport, engine."""

    def __init__(self, preset_path: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"AFPM-Studio  v{__version__}")
        self.resize(1600, 1000)

        # ----- central viewport -----------------------------------------------------
        self._viewport = ViewportWidget(self)
        self.setCentralWidget(self._viewport)

        # ----- docks ----------------------------------------------------------------
        self._param_dock = ParameterTreeDock(self)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self._param_dock)

        self._scope_dock = ScopePanelDock(self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._scope_dock)

        # Push initial geometry from the tree into the viewport, then
        # rebuild whenever a Geometry param or the topology changes.
        self._rebuild_geometry()
        self._param_dock.parameter_changed.connect(self._on_param_changed)
        self._param_dock.topology_changed.connect(self._on_topology_changed)

        # ----- physics engine -------------------------------------------------------
        self._engine = PhysicsEngine(self)
        # Seed engine with current tree values so the live state matches the UI.
        self._push_initial_params_to_engine()
        self._engine.state_changed.connect(self._on_engine_state)

        # ----- menus / toolbars / statusbar -----------------------------------------
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()

        # Route loguru INFO+ into the status bar.
        attach_qt_sink(self._on_log_message, level="INFO")

        # FPS counter refresh.
        self._fps_timer = QTimer(self)
        self._fps_timer.setInterval(500)
        self._fps_timer.timeout.connect(self._refresh_counters)
        self._fps_timer.start()

        if preset_path:
            self._load_preset(Path(preset_path))

        logger.info("MainWindow ready.")

    # ---------------------------------------------------------------------------
    # Menu / toolbar / statusbar construction
    # ---------------------------------------------------------------------------
    def _build_menus(self) -> None:
        mb = self.menuBar()

        file_menu = mb.addMenu("&File")
        file_menu.addAction(self._mk_action("&New", self._on_new, QKeySequence.StandardKey.New))
        file_menu.addAction(self._mk_action("&Open Preset...", self._on_open, QKeySequence.StandardKey.Open))
        file_menu.addAction(self._mk_action("&Save Preset...", self._on_save, QKeySequence.StandardKey.Save))
        file_menu.addSeparator()
        file_menu.addAction(self._mk_action("E&xport STEP/STL/CSV...", self._on_export))
        file_menu.addSeparator()
        file_menu.addAction(self._mk_action("E&xit", self.close, QKeySequence.StandardKey.Quit))

        sim_menu = mb.addMenu("&Simulation")
        sim_menu.addAction(self._mk_action("&Run", self._on_run, "F5"))
        sim_menu.addAction(self._mk_action("&Pause", self._on_pause, "F6"))
        sim_menu.addAction(self._mk_action("&Stop", self._on_stop, "F7"))
        sim_menu.addSeparator()
        sim_menu.addAction(self._mk_action(
            "Toggle Ripple Compensator", self._on_toggle_ripple, "Ctrl+R"))
        sim_menu.addSeparator()
        sim_menu.addAction(self._mk_action("Run &Validation Suite", self._on_validate))

        view_menu = mb.addMenu("&View")
        view_menu.addAction(self._param_dock.toggleViewAction())
        view_menu.addAction(self._scope_dock.toggleViewAction())
        view_menu.addSeparator()
        view_menu.addAction(self._mk_action("Reset View", self._viewport.reset_camera))
        view_menu.addAction(self._mk_action("Toggle X-Ray", self._viewport.toggle_xray))

        help_menu = mb.addMenu("&Help")
        help_menu.addAction(self._mk_action("&About", self._on_about))

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main", self)
        tb.setMovable(True)
        tb.setIconSize(tb.iconSize())
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        tb.addAction(self._mk_action("New", self._on_new))
        tb.addAction(self._mk_action("Open", self._on_open))
        tb.addAction(self._mk_action("Save", self._on_save))
        tb.addSeparator()
        tb.addAction(self._mk_action("Run", self._on_run))
        tb.addAction(self._mk_action("Pause", self._on_pause))
        tb.addAction(self._mk_action("Stop", self._on_stop))
        tb.addSeparator()
        tb.addAction(self._mk_action("Export", self._on_export))

    def _build_statusbar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)
        self._lbl_status = QLabel("Idle")
        self._lbl_speed = QLabel("ω: 0 rpm")
        self._lbl_torque = QLabel("T_em: 0.00 Nm")
        self._lbl_fps = QLabel("UI: -- FPS")
        sb.addWidget(self._lbl_status, 1)
        sb.addPermanentWidget(self._lbl_speed)
        sb.addPermanentWidget(self._lbl_torque)
        sb.addPermanentWidget(self._lbl_fps)

    def _mk_action(
        self,
        text: str,
        slot,
        shortcut: QKeySequence | QKeySequence.StandardKey | str | None = None,
        icon: QIcon | None = None,
    ) -> QAction:
        act = QAction(text, self)
        if icon is not None:
            act.setIcon(icon)
        if shortcut is not None:
            act.setShortcut(shortcut)
        act.triggered.connect(slot)
        return act

    # ---------------------------------------------------------------------------
    # Engine wiring
    # ---------------------------------------------------------------------------
    def _push_initial_params_to_engine(self) -> None:
        """Seed the engine from the parameter tree's current state."""
        snapshot = self._param_dock.current_engine_params()
        for path, setter_name in _ENGINE_SETTERS.items():
            if path in snapshot:
                getattr(self._engine, setter_name)(snapshot[path])

    def _on_engine_state(
        self,
        t: float,
        theta_m: float,
        omega_m: float,
        T_em: float,
        iq: float,
        T_ref: float,
    ) -> None:
        """Receive a state snapshot from the physics engine."""
        theta_deg = (theta_m * _RAD_TO_DEG) % 360.0
        rpm = omega_m * _RAD_S_TO_RPM
        # Drive the 3D viewport at the engine's mechanical angle.
        self._viewport.set_rotor_angle(theta_deg)
        # Feed scope channels.
        sample = {
            "t": t,
            "theta_m_deg": theta_deg,
            "theta_e_deg": (theta_deg * self._param_dock.pole_pairs()) % 360.0,
            "omega": omega_m,
            "rpm": rpm,
            "T_em": T_em,
            "T_ref": T_ref,
            "iq": iq,
        }
        self._scope_dock.push_sample(sample)
        # Status bar live readouts.
        self._lbl_speed.setText(f"ω: {rpm:7.1f} rpm")
        self._lbl_torque.setText(f"T_em: {T_em:+6.3f} Nm")

    # ---------------------------------------------------------------------------
    # Slots
    # ---------------------------------------------------------------------------
    def _on_new(self) -> None:
        logger.info("New project (defaults loaded).")
        self._engine.stop()
        self._scope_dock.clear_all()
        self._param_dock.load_defaults()
        self._rebuild_geometry()
        self._push_initial_params_to_engine()

    def _on_open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open preset",
            "data/presets",
            "AFPM preset (*.json);;All files (*.*)",
        )
        if path:
            self._load_preset(Path(path))

    def _on_save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save preset",
            "data/presets",
            "AFPM preset (*.json)",
        )
        if not path:
            return
        try:
            cfg = self._param_dock.current_afpm_config()
            save_preset(cfg, path)
            logger.success("Preset saved: {}", path)
        except Exception as exc:
            QMessageBox.warning(self, "Save failed", str(exc))
            logger.error("Preset save failed: {}", exc)

    def _on_export(self) -> None:
        logger.warning("Export not yet implemented (planned: Step 10).")

    def _on_run(self) -> None:
        self._engine.start()
        self._lbl_status.setText("Running (live physics)")
        logger.info("Physics engine started.")

    def _on_pause(self) -> None:
        self._engine.pause()
        self._lbl_status.setText("Paused")
        logger.info("Physics engine paused.")

    def _on_stop(self) -> None:
        self._engine.stop()
        self._scope_dock.clear_all()
        self._lbl_status.setText("Idle")
        logger.info("Physics engine stopped.")

    def _on_toggle_ripple(self) -> None:
        loop = self._engine._loop  # noqa: SLF001 -- intentional, no public toggle yet
        new_state = not (loop.ripple is not None and loop.ripple.enabled)
        self._engine.set_ripple_enabled(new_state)
        self._lbl_status.setText(
            f"Ripple compensator {'ON' if new_state else 'OFF'}"
        )
        logger.info("Ripple compensator {}", "ON" if new_state else "OFF")

    def _on_validate(self) -> None:
        logger.warning("Validation suite not yet implemented (planned: Step 10).")

    def _on_about(self) -> None:
        QMessageBox.about(
            self,
            "About AFPM-Studio",
            f"<b>AFPM-Studio</b> v{__version__}<br><br>"
            "Real-time 3D simulator for axial-flux permanent-magnet motors.<br>"
            "Step 1.7: Qt UI + FOC controller + analytical AFPM physics.<br><br>"
            "Steps 4-10 (FEM, full circuit, thermal, packaging) are pending.",
        )

    def _load_preset(self, path: Path) -> None:
        try:
            cfg = load_preset(path)
        except Exception as exc:
            QMessageBox.warning(self, "Load failed", str(exc))
            logger.error("Preset load failed: {}", exc)
            return
        self._engine.stop()
        self._scope_dock.clear_all()
        self._param_dock.load_config(cfg)
        self._rebuild_geometry()
        self._push_initial_params_to_engine()
        logger.success("Preset loaded: {} ({})", path, cfg.topology.value)

    def _rebuild_geometry(self) -> None:
        """Re-run the topology builder and push the bundle to the viewport."""
        cfg = self._param_dock.current_afpm_config()
        bundle = build_geometry(cfg)
        self._viewport.show_geometry(bundle)

    def _on_topology_changed(self, topology: Topology) -> None:
        self._rebuild_geometry()

    def _on_param_changed(self, path: str, si_value: float) -> None:
        """React to parameter-tree edits."""
        # Geometry edits rebuild the topology mesh.
        if path.startswith("Geometry/"):
            self._rebuild_geometry()
        # Any path mapped in _ENGINE_SETTERS retunes the live sim.
        setter_name = _ENGINE_SETTERS.get(path)
        if setter_name is not None:
            getattr(self._engine, setter_name)(si_value)
            logger.debug("Engine.{}({:g})", setter_name, si_value)

    # ---------------------------------------------------------------------------
    # Status helpers
    # ---------------------------------------------------------------------------
    def _on_log_message(self, msg: str) -> None:
        QTimer.singleShot(0, lambda: self._lbl_status.setText(msg))

    def _refresh_counters(self) -> None:
        fps = self._viewport.last_fps()
        self._lbl_fps.setText(f"UI: {fps:5.1f} FPS" if fps else "UI: -- FPS")

    def closeEvent(self, event) -> None:  # noqa: N802
        # Stop the timer, quit the worker event loop, and join the thread.
        # Must run before super().closeEvent destroys our children.
        self._engine.shutdown()
        super().closeEvent(event)
