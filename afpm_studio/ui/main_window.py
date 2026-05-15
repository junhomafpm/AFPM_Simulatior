"""Top-level Qt main window for AFPM-Studio.

Layout (Step 1 scaffold)::

    +-----------------------------------------------------------+
    | Menu | Toolbar (New Open Save Run Pause Export)           |
    +---------------+---------------------------+---------------+
    | Parameter     |                           | Scope panel   |
    | tree (left    |     3D viewport           | (right dock)  |
    |  dock)        |     (PyVistaQt)           |               |
    +---------------+---------------------------+---------------+
    | Status bar: Sim status | FPS | physics step Hz           |
    +-----------------------------------------------------------+

All three docks are floatable and re-arrangeable. The 3D viewport is the
central widget. Steps 2-10 plug their behavior into the slots stubbed here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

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
from ..logging_config import attach_qt_sink
from .parameter_tree import ParameterTreeDock
from .scope_panel import ScopePanelDock
from .viewport import ViewportWidget


class MainWindow(QMainWindow):
    """Top-level window. Owns docks, toolbar, status bar, viewport."""

    def __init__(self, preset_path: Optional[str] = None, parent: Optional[QWidget] = None) -> None:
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

        # Push initial geometry params from the tree into the viewport, then
        # rebuild whenever a geometry parameter changes.
        self._viewport.show_placeholder(self._param_dock.current_geom_params())
        self._param_dock.parameter_changed.connect(self._on_param_changed)

        # ----- menus / toolbars / statusbar -----------------------------------------
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()

        # Route loguru INFO+ into the status bar.
        attach_qt_sink(self._on_log_message, level="INFO")

        # FPS / physics counters refresh.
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
        self._lbl_fps = QLabel("UI: -- FPS")
        self._lbl_phys = QLabel("Physics: -- Hz")
        sb.addWidget(self._lbl_status, 1)
        sb.addPermanentWidget(self._lbl_fps)
        sb.addPermanentWidget(self._lbl_phys)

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
    # Slots: most are placeholders for Steps 2-10.
    # ---------------------------------------------------------------------------
    def _on_new(self) -> None:
        logger.info("New project (defaults loaded).")
        self._param_dock.load_defaults()
        self._viewport.stop_rotation()
        self._viewport.show_placeholder(self._param_dock.current_geom_params())

    def _on_open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open preset", "", "AFPM preset (*.json);;All files (*.*)"
        )
        if path:
            self._load_preset(Path(path))

    def _on_save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save preset", "", "AFPM preset (*.json)"
        )
        if path:
            logger.warning("Preset save not yet implemented (Step 2): {}", path)

    def _on_export(self) -> None:
        logger.warning("Export not yet implemented (planned: Step 10).")

    def _on_run(self) -> None:
        # Visualisation-only spin until Step 8 brings the real physics loop.
        self._viewport.start_rotation(rpm=120.0)
        self._lbl_status.setText("Rotor spinning (visualization, 120 rpm)")

    def _on_pause(self) -> None:
        self._viewport.stop_rotation()
        self._lbl_status.setText("Paused")

    def _on_stop(self) -> None:
        self._viewport.stop_rotation()
        self._lbl_status.setText("Idle")

    def _on_validate(self) -> None:
        logger.warning("Validation suite not yet implemented (planned: Step 10).")

    def _on_about(self) -> None:
        QMessageBox.about(
            self,
            "About AFPM-Studio",
            f"<b>AFPM-Studio</b> v{__version__}<br><br>"
            "Real-time 3D simulator for axial-flux permanent-magnet motors.<br>"
            "Step 1 scaffold: UI shell + dependency wiring.<br><br>"
            "Steps 2-10 (geometry, FEM, circuit, thermal, packaging) are pending.",
        )

    def _load_preset(self, path: Path) -> None:
        logger.warning("Preset loading not yet implemented (Step 2): {}", path)

    def _on_param_changed(self, path: str, si_value: float) -> None:
        """React to parameter-tree edits.

        For Step 1 we only rebuild the placeholder geometry if the changed
        path lives under ``Geometry/...``; Steps 2-8 will route other
        categories to circuit/material/thermal layers.
        """
        if path.startswith("Geometry/"):
            self._viewport.show_placeholder(self._param_dock.current_geom_params())

    # ---------------------------------------------------------------------------
    # Status helpers
    # ---------------------------------------------------------------------------
    def _on_log_message(self, msg: str) -> None:
        # loguru calls this from arbitrary threads; Qt label updates must be
        # main-thread. setText is thread-safe in practice for short strings,
        # but use a single-shot timer for safety.
        QTimer.singleShot(0, lambda: self._lbl_status.setText(msg))

    def _refresh_counters(self) -> None:
        fps = self._viewport.last_fps()
        self._lbl_fps.setText(f"UI: {fps:5.1f} FPS" if fps else "UI: -- FPS")
        self._lbl_phys.setText("Physics: idle")  # populated once Step 8 lands.
