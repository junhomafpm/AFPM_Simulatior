"""Embedded PyVista 3D viewport widget.

Responsibilities (post Step 2):

* Provide a Qt widget that hosts a VTK render window via :mod:`pyvistaqt`.
* Accept a :class:`afpm_studio.geometry.GeometryBundle` and render its
  named meshes with the standard colour map. Track which actors belong
  to the rotor so :meth:`set_rotor_angle` can pose them as one rigid
  body in response to the physics engine.
* Gracefully degrade to a static placeholder label when PyVista / VTK
  are missing or the OpenGL context cannot be created -- keeps
  ``python -m afpm_studio`` runnable in CI / headless environments.

Steps 3-8 will plug field-overlay scalars, streamlines, slot-Bezier
gizmos and click-to-probe through the same actor inventory.
"""

from __future__ import annotations

import contextlib
import time

from loguru import logger
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..geometry import (
    COLORS,
    AFPMConfig,
    GeometryBundle,
    Topology,
    build_geometry,
)


class ViewportWidget(QWidget):
    """Central 3D viewport. Wraps a pyvistaqt QtInteractor when available."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._fps_last = 0.0
        self._fps_t0 = time.perf_counter()
        self._fps_frames = 0

        self._plotter = None  # type: ignore[assignment]
        self._xray = False

        # Rotor pose state. Absolute mechanical angle in degrees,
        # accumulated across rebuilds so geometry edits don't snap
        # the spin while the engine is driving it.
        self._rotor_actors: list = []
        self._rotor_angle_deg: float = 0.0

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
        self._plotter.camera_position = "iso"

        # Boot with a default YASA stand-in so the user sees something.
        self.show_geometry(build_geometry(AFPMConfig()))

        with contextlib.suppress(Exception):
            self._plotter.iren.add_observer("EndEvent", self._on_render_end)  # type: ignore[attr-defined]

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
    # Public API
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
            with contextlib.suppress(Exception):
                actor.GetProperty().SetOpacity(0.35 if self._xray else 1.0)
        self._plotter.render()
        logger.debug("X-ray mode: {}", self._xray)

    def show_geometry(self, bundle: GeometryBundle) -> None:
        """Render *bundle*'s named meshes, capturing rotor actors.

        Preserves the current rotor angle so a parameter edit during a
        running simulation doesn't snap the rotor back to zero.
        """
        if self._plotter is None:
            return

        prev_angle = self._rotor_angle_deg
        self._plotter.clear()
        self._rotor_actors = []
        self._plotter.add_axes(interactive=False, line_width=2)

        rotor_set = set(bundle.rotor_actor_names)
        for name in bundle.meshes.keys():  # noqa: SIM118 (MultiBlock has no __contains__)
            mesh = bundle.meshes[name]
            if mesh is None or mesh.n_points == 0:
                continue
            color = COLORS.get(name, (0.6, 0.6, 0.6))
            actor = self._plotter.add_mesh(
                mesh,
                color=color,
                name=name,
                smooth_shading=False,
            )
            if name in rotor_set:
                self._rotor_actors.append(actor)

        if prev_angle:
            for actor in self._rotor_actors:
                with contextlib.suppress(Exception):
                    actor.SetOrientation(0.0, 0.0, prev_angle)

        self.reset_camera()

    def show_placeholder(self, params: dict | None = None) -> None:
        """Backward-compatible shim.

        Maps the legacy SI ``params`` dict onto an :class:`AFPMConfig`
        with topology = SSSR and forwards to :meth:`show_geometry`. The
        modern path is to build :class:`GeometryBundle` upstream.
        """
        if params is None:
            cfg = AFPMConfig(topology=Topology.SSSR)
        else:
            cfg = AFPMConfig(
                topology=Topology.SSSR,
                D_o=float(params.get("D_o", 0.240)),
                D_i=float(params.get("D_i", 0.150)),
                L_axial=float(params.get("L_axial", 0.060)),
                g=float(params.get("g", 0.001)),
                h_m=float(params.get("h_m", 0.006)),
                alpha_p=float(params.get("alpha_p", 0.78)),
                p_pairs=max(1, int(round(params.get("p_pairs", 8)))),
                Q_s=max(3, int(round(params.get("Q", 24)))),
            )
        self.show_geometry(build_geometry(cfg))

    # ---------------------------------------------------------------------------
    # Rotor pose -- driven externally by the physics engine.
    # ---------------------------------------------------------------------------
    def set_rotor_angle(self, theta_deg: float) -> None:
        """Set absolute mechanical-angle pose of the rotor actors."""
        if self._plotter is None or not self._rotor_actors:
            return
        wrapped = theta_deg % 360.0
        self._rotor_angle_deg = wrapped
        for actor in self._rotor_actors:
            with contextlib.suppress(Exception):
                actor.SetOrientation(0.0, 0.0, wrapped)
        self._plotter.render()

    @property
    def rotor_angle_deg(self) -> float:
        return self._rotor_angle_deg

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
            with contextlib.suppress(Exception):
                self._plotter.close()
        super().closeEvent(event)
