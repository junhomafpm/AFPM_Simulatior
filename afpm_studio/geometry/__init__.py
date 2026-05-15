"""Parametric AFPM geometry builders.

Planned (Step 2):

* :class:`AFPMConfig` - frozen dataclass mirroring :mod:`afpm_studio.ui.parameter_tree`.
* :func:`build_geometry(cfg)` - returns a :class:`pyvista.MultiBlock` containing
  named meshes for stator, rotor, magnets, shaft, frame, end-turns.
* Topology-specific builders: :func:`build_sssr`, :func:`build_torus_ns`,
  :func:`build_torus_nn`, :func:`build_yasa`, :func:`build_coreless`.

Planned (Step 3):

* :class:`BezierSlotProfile` - editable Bezier slot cross-section with
  control-point manipulation and constraint validation.
* :func:`stitch_slot_into_disc` - replaces the slotted annulus of a single
  stator without rebuilding the whole disc (incremental remesh).
"""

from __future__ import annotations

__all__: list[str] = []
