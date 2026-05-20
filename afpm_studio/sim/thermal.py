"""4-node Lumped-Parameter Thermal Network for AFPM.

Simplified version of the Mellor–Roberts–Turner 1991 17-node LPTN,
kept to four nodes so it can be integrated explicitly inside the
33 ms UI tick without slowing the physics loop:

    Winding ──R_wi──> Iron ──R_ia──> Ambient
       │                              ▲
       └───────────R_wa──────────────┘   (parallel direct path)

    Magnet ──R_ma──> Ambient
       │
       └─R_mi─ Iron (radiation/conduction across airgap)

Heat sources:

* ``Q_w`` (winding) = copper loss (P_cu) — from :mod:`losses`.
* ``Q_i`` (iron)    = iron loss (P_fe).
* ``Q_m`` (magnet)  = magnet eddy loss (P_m).

State variables ``T_w, T_i, T_m`` evolve under

.. math::
    C_i \\dot T_i = Q_i - (T_i - T_w)/R_{wi} - (T_i - T_a)/R_{ia}
                   - (T_i - T_m)/R_{mi}

(and analogous for nodes w, m), where ``T_a`` is the ambient
temperature (fixed input from the UI parameter tree). Forward Euler at
33 ms is OK since the thermal time constants are 10² – 10³ s — many
orders larger than the integration step.

Capacitances + resistances are computed from geometry + standard
material properties (Cu, NdFeB, M-19 silicon steel). All values are
**engineering ballparks** suitable for trend tracking but **not** for
absolute temperature certification — Step 7 will swap this for the
full 17-node Mellor model and validation case D (≤2 K vs Mellor 1991).

References
----------
.. [Mel91] P. H. Mellor, D. Roberts, D. R. Turner, "Lumped parameter
   thermal model for electrical machines of TEFC design", IEE Proc. B,
   138(5), Sep. 1991, pp. 205-218.
.. [Pyr14] Pyrhönen et al., 2014, ch. 12 (thermal).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from afpm_studio.geometry import AFPMConfig

# Material constants (handbook values).
_RHO_CU: float = 8960.0       # [kg/m³]
_RHO_FE: float = 7650.0       # [kg/m³] silicon steel
_RHO_NDFEB: float = 7500.0    # [kg/m³]
_CP_CU: float = 385.0         # [J/kg·K]
_CP_FE: float = 460.0         # [J/kg·K]
_CP_NDFEB: float = 440.0      # [J/kg·K]

# Heat-transfer coefficients for TEFC AFPM (forced air through
# stator), Mellor 1991 ballpark.
_H_AMBIENT: float = 25.0      # [W/m²·K] natural convection
_K_AIRGAP: float = 0.026      # [W/m·K] air thermal conductivity
_K_INSULATION: float = 0.20   # [W/m·K] varnish / impregnation


@dataclass
class ThermalState:
    """Live temperatures [°C] at the four nodes."""

    T_winding: float = 25.0
    T_iron: float = 25.0
    T_magnet: float = 25.0
    T_ambient: float = 25.0   # input (held)


@dataclass
class LPTN4:
    """4-node LPTN parameters frozen from a geometry snapshot."""

    # Capacitances [J/K]
    C_winding: float
    C_iron: float
    C_magnet: float

    # Thermal resistances [K/W]
    R_wi: float    # winding -> iron (insulation + slot fill)
    R_ia: float    # iron -> ambient (housing convection)
    R_wa: float    # winding -> ambient (end-turn convection direct)
    R_mi: float    # magnet -> iron (airgap conduction)
    R_ma: float    # magnet -> ambient (rotor disc convection)

    # Reference geometry (for log).
    cfg: AFPMConfig | None = field(default=None, repr=False)


def build_lptn(cfg: AFPMConfig) -> LPTN4:
    """Derive the 4-node LPTN parameters from the design.

    Capacitances are integrated mass × specific heat. Resistances are
    1-D conduction (k·A / L) or convective surface (1 / (h·A)) terms.
    """
    R_o = 0.5 * cfg.D_o
    R_i = 0.5 * cfg.D_i
    R_avg = 0.5 * (R_o + R_i)
    area_annulus = math.pi * (R_o * R_o - R_i * R_i)

    # ----- masses (rough volumetric estimates) ---------------------------
    h_tooth = 0.40 * cfg.L_axial
    V_iron = area_annulus * (cfg.h_yoke + h_tooth * cfg.tooth_fill)
    n_stators = 2 if cfg.topology.value in ("yasa", "torus_ns", "torus_nn") else 1
    V_iron *= n_stators
    m_iron = V_iron * _RHO_FE

    V_magnet = area_annulus * cfg.h_m * cfg.alpha_p
    m_magnet = V_magnet * _RHO_NDFEB

    # Winding mass: total copper volume per phase × 3 phases.
    A_slot = (2 * math.pi * R_avg / cfg.Q_s) * (1.0 - cfg.tooth_fill) * h_tooth
    V_copper = cfg.Q_s * A_slot * cfg.fill_factor
    m_copper = V_copper * _RHO_CU

    # ----- capacitances ---------------------------------------------------
    C_winding = max(1.0, m_copper * _CP_CU)
    C_iron = max(1.0, m_iron * _CP_FE)
    C_magnet = max(1.0, m_magnet * _CP_NDFEB)

    # ----- resistances ----------------------------------------------------
    # Winding -> iron through varnish (~0.2 mm equivalent insulation).
    A_w_to_i = cfg.Q_s * (2 * (h_tooth + (2 * math.pi * R_avg / cfg.Q_s))) * (R_o - R_i)
    L_ins = 0.20e-3
    R_wi = max(1.0e-3, L_ins / max(1.0e-9, _K_INSULATION * A_w_to_i))

    # Iron -> ambient through housing (natural convection, ~25 W/m²K).
    # Surface = outer cylinder + two disc faces.
    A_housing = 2 * math.pi * R_o * cfg.L_axial + 2 * area_annulus
    R_ia = 1.0 / max(1.0e-9, _H_AMBIENT * A_housing)

    # Direct winding -> ambient via end-turns (parallel path).
    A_endturn = 2 * cfg.Q_s * cfg.end_turn_extension * (2 * math.pi * R_avg / cfg.Q_s)
    R_wa = 1.0 / max(1.0e-9, _H_AMBIENT * A_endturn)

    # Magnet -> iron through airgap (conduction across thin air layer).
    A_airgap = area_annulus * cfg.alpha_p
    R_mi = max(1.0e-3, cfg.g / max(1.0e-9, _K_AIRGAP * A_airgap))

    # Magnet -> ambient through rotor disc back-iron convection.
    A_rotor_disc = area_annulus
    R_ma = 1.0 / max(1.0e-9, _H_AMBIENT * A_rotor_disc)

    return LPTN4(
        C_winding=C_winding, C_iron=C_iron, C_magnet=C_magnet,
        R_wi=R_wi, R_ia=R_ia, R_wa=R_wa, R_mi=R_mi, R_ma=R_ma,
        cfg=cfg,
    )


def step_lptn(
    state: ThermalState, lptn: LPTN4,
    *, Q_w: float, Q_i: float, Q_m: float, dt: float,
) -> ThermalState:
    """Integrate one ``dt`` second of the 4-node LPTN (forward Euler).

    Parameters
    ----------
    state : ThermalState
        Current temperatures (mutated in-place; also returned for
        method-chain convenience).
    Q_w, Q_i, Q_m : float
        Heat injected at the winding / iron / magnet nodes [W].
    dt : float
        Integration step [s]. The LPTN's smallest time constant is
        ``min(C·R)`` which is well above 1 s for typical AFPM, so a
        33 ms UI tick is comfortable.
    """
    Ta = state.T_ambient
    Tw = state.T_winding
    Ti = state.T_iron
    Tm = state.T_magnet

    # Heat flows out of each node.
    q_w_to_i = (Tw - Ti) / lptn.R_wi
    q_w_to_a = (Tw - Ta) / lptn.R_wa
    q_i_to_a = (Ti - Ta) / lptn.R_ia
    q_m_to_i = (Tm - Ti) / lptn.R_mi
    q_m_to_a = (Tm - Ta) / lptn.R_ma

    dTw_dt = (Q_w - q_w_to_i - q_w_to_a) / lptn.C_winding
    dTi_dt = (Q_i + q_w_to_i + q_m_to_i - q_i_to_a) / lptn.C_iron
    dTm_dt = (Q_m - q_m_to_i - q_m_to_a) / lptn.C_magnet

    state.T_winding = Tw + dTw_dt * dt
    state.T_iron = Ti + dTi_dt * dt
    state.T_magnet = Tm + dTm_dt * dt
    return state


def steady_state(
    lptn: LPTN4, *, T_ambient: float, Q_w: float, Q_i: float, Q_m: float,
) -> ThermalState:
    """Solve the linear LPTN for steady-state temperatures.

    Useful for plant initialisation: avoids waiting tens of seconds
    for the transient solution to settle on UI start.

    System (3 unknowns, 3 equations):

        (1/R_wi + 1/R_wa) T_w - (1/R_wi) T_i        = Q_w + T_a/R_wa
        -(1/R_wi) T_w + (1/R_wi + 1/R_ia + 1/R_mi) T_i - (1/R_mi) T_m = Q_i + T_a/R_ia
        -(1/R_mi) T_i + (1/R_mi + 1/R_ma) T_m       = Q_m + T_a/R_ma
    """
    import numpy as np

    Ta = T_ambient
    A = np.array([
        [1 / lptn.R_wi + 1 / lptn.R_wa, -1 / lptn.R_wi, 0.0],
        [-1 / lptn.R_wi,
         1 / lptn.R_wi + 1 / lptn.R_ia + 1 / lptn.R_mi,
         -1 / lptn.R_mi],
        [0.0, -1 / lptn.R_mi, 1 / lptn.R_mi + 1 / lptn.R_ma],
    ])
    b = np.array([
        Q_w + Ta / lptn.R_wa,
        Q_i + Ta / lptn.R_ia,
        Q_m + Ta / lptn.R_ma,
    ])
    Tw, Ti, Tm = np.linalg.solve(A, b)
    return ThermalState(
        T_winding=float(Tw), T_iron=float(Ti), T_magnet=float(Tm),
        T_ambient=Ta,
    )
