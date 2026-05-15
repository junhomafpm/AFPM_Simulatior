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

import numpy as np
from loguru import logger
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


def _annular_sector(
    r_in: float,
    r_out: float,
    t0: float,
    t1: float,
    z0: float,
    z1: float,
    n_arc: int = 28,
):
    """Closed solid annular sector between two radii, two angles, two heights.

    Returns a :class:`pyvista.PolyData` with explicit quad faces for both
    end-caps, the outer and inner side walls, and the two radial side walls.
    Robust for non-convex annular shapes (does not rely on VTK's polygon
    triangulator).
    """
    import pyvista as pv

    n = n_arc + 1
    thetas = np.linspace(t0, t1, n)
    cos_t, sin_t = np.cos(thetas), np.sin(thetas)

    pts = np.zeros((4 * n, 3), dtype=float)
    pts[0:n, 0] = r_out * cos_t
    pts[0:n, 1] = r_out * sin_t
    pts[0:n, 2] = z0
    pts[n:2 * n, 0] = r_in * cos_t
    pts[n:2 * n, 1] = r_in * sin_t
    pts[n:2 * n, 2] = z0
    pts[2 * n:3 * n, 0] = r_out * cos_t
    pts[2 * n:3 * n, 1] = r_out * sin_t
    pts[2 * n:3 * n, 2] = z1
    pts[3 * n:4 * n, 0] = r_in * cos_t
    pts[3 * n:4 * n, 1] = r_in * sin_t
    pts[3 * n:4 * n, 2] = z1

    faces: list[int] = []
    for i in range(n - 1):
        faces.extend([4, i + 1, i, n + i, n + i + 1])                       # bottom (-z)
        faces.extend([4, 2 * n + i, 2 * n + i + 1, 3 * n + i + 1, 3 * n + i])  # top (+z)
        faces.extend([4, i, i + 1, 2 * n + i + 1, 2 * n + i])               # outer wall
        faces.extend([4, n + i + 1, n + i, 3 * n + i, 3 * n + i + 1])       # inner wall
    faces.extend([4, 0, 2 * n, 3 * n, n])                                    # radial end @ t0
    faces.extend([4, n - 1, 2 * n - 1, 4 * n - 1, 3 * n - 1])                # radial end @ t1

    return pv.PolyData(pts, faces=np.array(faces, dtype=np.int64))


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

        # Rotor animation state.
        self._rotor_actors: list = []
        self._rotation_angle_deg: float = 0.0  # cumulative
        self._rotation_rpm: float = 0.0
        self._rot_timer = QTimer(self)
        self._rot_timer.setInterval(33)  # ~30 Hz visual
        self._rot_timer.timeout.connect(self._on_rotate_tick)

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

    def show_placeholder(self, params: Optional[dict] = None) -> None:
        """Replace scene contents with an exposed-internal AFPM stand-in.

        Parameters
        ----------
        params : dict, optional
            Geometry overrides in SI units. Recognised keys: ``D_o`` (outer
            diameter), ``D_i`` (inner diameter), ``L_axial``, ``g`` (airgap),
            ``h_m`` (magnet thickness), ``alpha_p`` (pole-arc ratio),
            ``p_pairs`` (pole pairs), ``Q`` (slot count). Missing keys fall
            back to the canonical default values.
        """
        if self._plotter is None:
            return
        import pyvista as pv

        # Preserve current rotation so a tree-edit-driven rebuild doesn't
        # snap the rotor back to zero while animation is running.
        prev_angle = self._rotation_angle_deg

        self._plotter.clear()
        self._rotor_actors = []
        self._plotter.add_axes(interactive=False, line_width=2)

        # ----- pull params (SI) -------------------------------------------------
        p = params or {}
        D_o = float(p.get("D_o", 0.240))
        D_i = float(p.get("D_i", 0.150))
        L_axial = float(p.get("L_axial", 0.040))
        airgap_real = float(p.get("g", 0.001))
        h_m = float(p.get("h_m", 0.006))
        alpha_p = float(p.get("alpha_p", 0.78))
        p_pairs = max(1, int(round(p.get("p_pairs", 8))))
        Q = max(3, int(round(p.get("Q", 24))))

        # ----- visual dimensions ------------------------------------------------
        R_OUT = D_o / 2.0
        R_IN = D_i / 2.0
        if R_IN >= R_OUT:
            R_IN = R_OUT * 0.5
        SHAFT_R = min(R_IN * 0.5, 0.020)

        # Distribute L_axial across stator stack + airgap (x6 viz) + rotor stack.
        STATOR_TOOTH_T = 0.50 * L_axial
        STATOR_YOKE_T = 0.18 * L_axial
        ROTOR_T = max(h_m, 0.20 * L_axial)
        ROTOR_BACK_T = 0.18 * L_axial
        AIRGAP_VIZ = max(0.005, airgap_real * 6.0)

        P_POLES = 2 * p_pairs
        tooth_fill = 0.55
        magnet_fill = max(0.30, min(0.98, alpha_p))

        # ----- stator teeth (Q wedges separated by visible slots) ---------------
        z_tooth_lo = AIRGAP_VIZ / 2
        z_tooth_hi = z_tooth_lo + STATOR_TOOTH_T
        teeth = pv.MultiBlock()
        dt = 2.0 * np.pi / Q
        for k in range(Q):
            tc = 2.0 * np.pi * k / Q
            teeth.append(
                _annular_sector(
                    R_IN, R_OUT,
                    tc - dt * tooth_fill / 2.0,
                    tc + dt * tooth_fill / 2.0,
                    z_tooth_lo, z_tooth_hi,
                )
            )
        self._plotter.add_mesh(
            teeth.combine(), color=(0.72, 0.74, 0.78),
            name="stator_teeth", smooth_shading=False,
        )

        # ----- stator yoke (full annulus behind the teeth) ----------------------
        yoke = _annular_sector(
            R_IN, R_OUT + 0.005,
            0.0, 2.0 * np.pi,
            z_tooth_hi, z_tooth_hi + STATOR_YOKE_T,
            n_arc=96,
        )
        self._plotter.add_mesh(yoke, color=(0.55, 0.55, 0.58), name="stator_yoke")

        # ----- rotor magnets (alternating N=red, S=blue) ------------------------
        z_mag_hi = -AIRGAP_VIZ / 2
        z_mag_lo = z_mag_hi - ROTOR_T
        dp = 2.0 * np.pi / P_POLES
        mag_n = pv.MultiBlock()
        mag_s = pv.MultiBlock()
        for k in range(P_POLES):
            tc = 2.0 * np.pi * k / P_POLES
            seg = _annular_sector(
                R_IN, R_OUT,
                tc - dp * magnet_fill / 2.0,
                tc + dp * magnet_fill / 2.0,
                z_mag_lo, z_mag_hi,
            )
            (mag_n if k % 2 == 0 else mag_s).append(seg)
        a_mag_n = self._plotter.add_mesh(
            mag_n.combine(), color=(0.85, 0.27, 0.22), name="magnets_N",
        )
        a_mag_s = self._plotter.add_mesh(
            mag_s.combine(), color=(0.22, 0.40, 0.85), name="magnets_S",
        )

        # ----- rotor back iron --------------------------------------------------
        back_iron = _annular_sector(
            R_IN - 0.005, R_OUT + 0.005,
            0.0, 2.0 * np.pi,
            z_mag_lo - ROTOR_BACK_T, z_mag_lo,
            n_arc=96,
        )
        a_back = self._plotter.add_mesh(
            back_iron, color=(0.32, 0.28, 0.28), name="rotor_back",
        )

        # The shaft rotates with the rotor too.
        self._rotor_actors = [a_mag_n, a_mag_s, a_back]

        # ----- shaft ------------------------------------------------------------
        shaft_h = (z_tooth_hi + STATOR_YOKE_T) - (z_mag_lo - ROTOR_BACK_T) + 0.04
        shaft_z = ((z_tooth_hi + STATOR_YOKE_T) + (z_mag_lo - ROTOR_BACK_T)) / 2.0
        shaft = pv.Cylinder(
            center=(0.0, 0.0, shaft_z),
            direction=(0.0, 0.0, 1.0),
            radius=SHAFT_R,
            height=shaft_h,
            resolution=48,
        )
        a_shaft = self._plotter.add_mesh(shaft, color=(0.30, 0.30, 0.34), name="shaft")
        self._rotor_actors.append(a_shaft)

        # Restore prior rotation pose so editing a param mid-spin doesn't snap
        # the rotor visually.
        if prev_angle:
            for actor in self._rotor_actors:
                try:
                    actor.RotateZ(prev_angle)
                except Exception:
                    pass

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
    # Rotor animation (visualization only -- decoupled from physics)
    # ---------------------------------------------------------------------------
    def start_rotation(self, rpm: float = 120.0) -> None:
        """Spin the rotor at *rpm* (visualization speed, not physics)."""
        if self._plotter is None or not self._rotor_actors:
            return
        self._rotation_rpm = float(rpm)
        if not self._rot_timer.isActive():
            self._rot_timer.start()
        logger.info("Rotor visualization at {:.1f} rpm.", self._rotation_rpm)

    def stop_rotation(self) -> None:
        if self._rot_timer.isActive():
            self._rot_timer.stop()
            logger.info("Rotor stopped (angle={:.1f} deg).", self._rotation_angle_deg)

    def is_rotating(self) -> bool:
        return self._rot_timer.isActive()

    def set_rotation_speed(self, rpm: float) -> None:
        self._rotation_rpm = float(rpm)

    def _on_rotate_tick(self) -> None:
        if self._plotter is None or not self._rotor_actors:
            return
        dt = self._rot_timer.interval() / 1000.0
        delta_deg = self._rotation_rpm * 6.0 * dt  # rpm -> deg/s factor of 6
        self._rotation_angle_deg = (self._rotation_angle_deg + delta_deg) % 360.0
        for actor in self._rotor_actors:
            try:
                actor.RotateZ(delta_deg)
            except Exception:
                continue
        self._plotter.render()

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
