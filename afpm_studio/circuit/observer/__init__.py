"""Torque / state observers.

Reserved slot for the Step-6 torque observer that will feed
``torque_meas`` into :class:`~afpm_studio.circuit.controller.foc.TorqueLoop`.

Until Step 6 lands, the analytical fixture in
``tests/analytical/afpm_torque_model.py`` plays that role.
"""

from __future__ import annotations
