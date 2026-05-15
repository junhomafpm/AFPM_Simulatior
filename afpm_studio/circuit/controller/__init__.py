"""FOC-class controllers.

The :mod:`afpm_studio.circuit.controller.foc` subpackage holds the pieces
intended for Step 6's field-oriented control loop. They are built here as
Step-6 pre-work so the algorithms (and their pytest coverage) are locked
in before real Maxwell-stress / observer torque sources arrive in Step 5.

A torque observer slot is reserved in
:mod:`afpm_studio.circuit.observer` for the Step-6 estimator that will
replace the analytical torque source used in the pre-work tests.
"""

from __future__ import annotations
