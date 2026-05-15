"""Embedded PyVista 3D viewport widget.

Step 1 responsibilities:

* Provide a Qt widget that hosts a VTK render window via :mod:`pyvistaqt`.
* Show a placeholder scene (axes + a stand-in AFPM stack) so the user can
  immediately see something on launch.
* Expose hooks (:meth:`set_mesh`, :meth:`overlay_scalar`, :meth:`reset_camera`,
  :meth:`toggle_xray`) that Steps 2-8 wire to real geometry / fields.

The widget gracefully degrades to a static placeholder label when PyVista /
VTK are missing or the OpenGL context cannot be created — this keeps `python
-m afpm_studio` runnable in CI / headless environments.
"""

from __future__ import annotations

import time
from typing import Optional

from loguru import logger
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class ViewportWidget(QWidget):
    """Central 3D viewport. Wraps a pyvistaqt QtInteractor when available."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._fps_last = 0.0
        self._fps_t0 = time.perf_counter()
        self._fps_frames = 0

        self._plotter = None  # type: ignore[assignment]
        self._xray = False

        try:
            self._init_pyvista()
        except Exception as exc:  # pragma: no cover - environment dependent
            logger.warning("PyVista viewport unavailable, falling back to placeholder: {}", exc)
            self._init_placeholder(str(exc))

    # ---------------------------------------------------------------------------
    # Construction paths
    # ---------------------------------------------------------------------------
    def _init_pyvista(self) -> None:
        import pyvista as pv
        from pyvistaqt import QtInteractor

        pv.global_theme.background = (0.12, 0.12, 0.13)
        pv.global_theme.font.color = "white"
        pv.global_theme.show_edges = False
        pv.global_theme.lighting = True

        self._plotter = QtInteractor(parent=self)
        self._layout.addWidget(self._plotter.interactor)

        self._plotter.add_axes(interactive=False, line_width=2)
        self._plotter.show_grid(color="gray")
        self._plotter.camera_position = "iso"

        self.show_placeholder()

        # Hook a render-complete callback for crude FPS estimation.
        try:
            self._plotter.iren.add_observer("EndEvent", self._on_render_end)  # type: ignore[attr-defined]
        except Exception:
            pass

        logger.info("PyVista viewport initialized.")

    def _init_placeholder(self, reason: str) -> None:
        lbl = QLabel(
            "3D viewport unavailable.\n\n"
            f"Reason: {reason}\n\n"
            "Install pyvista + pyvistaqt + vtk to enable rendering."
        )
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #aaa; background: #1e1e1e; padding: 24px;")
        self._layout.addWidget(lbl)

    # ---------------------------------------------------------------------------
    # Public API used by MainWindow / Steps 2-8
    # ---------------------------------------------------------------------------
    def reset_camera(self) -> None:
        if self._plotter is None:
            return
        self._plotter.reset_camera()
        self._plotter.camera_position = "iso"
        self._plotter.render()

    def toggle_xray(self) -> None:
        if self._plotter is None:
            return
        self._xray = not self._xray
        for actor in self._plotter.renderer.actors.values():
            try:
                actor.GetProperty().SetOpacity(0.35 if self._xray else 1.0)
            except Exception:  # actor lacks property
                continue
        self._plotter.render()
        logger.debug("X-ray mode: {}", self._xray)

    def show_placeholder(self) -> None:
        """Replace scene contents with a representative AFPM stand-in."""
        if self._plotter is None:
            return
        import pyvista as pv

        self._plotter.clear()
        self._plotter.add_axes(interactive=False, line_width=2)
        self._plotter.show_grid(color="gray")

        # Stand-in axial-flux disc stack: stator + airgap + rotor.
        stator = pv.Cylinder(
            center=(0, 0, 0.005),
            direction=(0, 0, 1),
            radius=0.10,
            height=0.020,
            resolution=80,
        )
        rotor = pv.Cylinder(
            center=(0, 0, -0.010),
            direction=(0, 0, 1),
            radius=0.10,
            height=0.010,
            resolution=80,
        )
        shaft = pv.Cylinder(
            center=(0, 0, 0),
            direction=(0, 0, 1),
            radius=0.015,
            height=0.050,
            resolution=40,
        )
        self._plotter.add_mesh(stator, color=(0.65, 0.65, 0.70), name="stator")
        self._plotter.add_mesh(rotor, color=(0.45, 0.30, 0.30), name="rotor")
        self._plotter.add_mesh(shaft, color=(0.30, 0.30, 0.35), name="shaft")
        self._plotter.add_text(
            "AFPM-Studio - Step 1 scaffold\n(placeholder geometry)",
            position="upper_left",
            font_size=9,
            color="white",
        )
        self.reset_camera()

    def set_mesh(self, name: str, mesh, **kwargs) -> None:
        """Add or replace a named mesh actor. Stub used by later steps."""
        if self._plotter is None:
            return
        self._plotter.add_mesh(mesh, name=name, **kwargs)
        self._plotter.render()

    def overlay_scalar(self, name: str, array_name: str, cmap: str = "viridis") -> None:
        """Re-color an existing mesh actor by a scalar array. Stub."""
        # Real implementation arrives with Step 4 (field viz).
        if self._plotter is None:
            return
        try:
            actor = self._plotter.renderer.actors.get(name)
            if actor is None:
                return
            mapper = actor.GetMapper()
            mapper.SelectColorArray(array_name)
            mapper.SetScalarModeToUsePointFieldData()
            self._plotter.render()
        except Exception as exc:  # pragma: no cover
            logger.debug("overlay_scalar failed: {}", exc)

    def last_fps(self) -> float:
        return self._fps_last

    # ---------------------------------------------------------------------------
    # Internal
    # ---------------------------------------------------------------------------
    def _on_render_end(self, *_args) -> None:
        self._fps_frames += 1
        now = time.perf_counter()
        dt = now - self._fps_t0
        if dt >= 0.5:
            self._fps_last = self._fps_frames / dt
            self._fps_t0 = now
            self._fps_frames = 0

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(1000, 800)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._plotter is not None:
            try:
                self._plotter.close()
            except Exception:
                pass
        super().closeEvent(event)
