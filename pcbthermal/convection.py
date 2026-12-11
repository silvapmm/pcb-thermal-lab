#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file convection.py
@brief Heat transfer coefficient of the board faces from correlations: natural and forced convection plus radiation.
@details Used when the board cooling mode is "computed" (the user does not type h). All functions use SI units and
         temperatures in degC at the interface. Sources and limits: docs/models.md section 5.
"""

import math

import numpy as np

SIGMA = 5.670374419e-8          # Stefan-Boltzmann constant (W/m2K4)
G = 9.80665                     # Gravity (m/s2)
P_ATM = 101325.0                # Air pressure (Pa)
R_AIR = 287.05                  # Specific gas constant of air (J/kgK)
NATURAL_FORMS = ("general", "laminar")   # Forms of the vertical-plate natural convection correlation (Board.natural_form)
CP_AIR = 1007.0                 # Specific heat of air (J/kgK), within 1 % between 250 and 450 K


def air_properties(t_film_c):
    """!
    @brief Properties of dry air at atmospheric pressure (Sutherland-type fits).
    @details Within 2.2 % of Lienhard Table A.6 from 250 to 400 K; at 450 K the Prandtl number is 3.5 % low (and alpha 2.4 % high) because the specific heat is held at 1007 J/kgK
             (the table has 1021). Film temperatures of boards stay below 400 K, so h is not affected (audit L1L5, docs/theory.md 8).
    @param t_film_c Film temperature in degC.
    @return Dict with k (W/mK), nu (m2/s), alpha (m2/s), pr and beta (1/K).
    """
    t = t_film_c + 273.15
    mu = 1.458e-6 * t ** 1.5 / (t + 110.4)                              # Dynamic viscosity (Pa s)
    k = 2.648e-3 * t ** 1.5 / (t + 245.4 * 10.0 ** (-12.0 / t))         # Conductivity (W/mK)
    rho = P_ATM / (R_AIR * t)
    return {"k": k, "nu": mu / rho, "alpha": k / (rho * CP_AIR), "pr": mu * CP_AIR / k, "beta": 1.0 / t}


def rayleigh(delta_t, length, props):
    """!
    @brief Rayleigh number of a heated surface.
    @param delta_t Temperature difference between surface and air in kelvin (absolute value is used).
    @param length Characteristic length in metres.
    @param props Air properties from air_properties().
    @return Dimensionless Ra.
    """
    return G * props["beta"] * abs(delta_t) * length ** 3 / (props["nu"] * props["alpha"])


# Face turned down: Nu = C Ra^n on L = A/P. C is the average of the Pr 0.71 integral-method results summarised by Goldstein and Lau (all their constants 0.44 to 0.527;
# Yovanovich and Jafarpur 1993, p 8), n = 1/5
DOWN_COEFFICIENT = 0.475
DOWN_EXPONENT = 0.2

# Face turned up: Nu = 0.54 Ra^(1/4) up to UP_LIMIT (Lloyd and Moran, as reprinted by Yovanovich and Jafarpur 1993, p 7), then the turbulent branch of Raithby and Hollands
# printed by Lienhard 2024 as eq. 8.35 (printed p 435, PDF p 449, read on the page image): Nu = 0.14 Ra^(1/3) (1 + 0.0107 Pr)/(1 + 0.01 Pr), 0.024 <= Pr <= 2000
UP_COEFFICIENT = 0.54
UP_LIMIT = 1e7
TURBULENT_UP_COEFFICIENT = 0.14
TURBULENT_UP_PR = (0.0107, 0.01)


def h_natural_horizontal(t_surface, t_ambient, length, facing_up):
    """!
    @brief Natural convection coefficient of a horizontal plate.
    @details Hot surface facing up: Nu = 0.54 Ra^(1/4) up to Ra = 1e7, then Nu = 0.14 Ra^(1/3) (1 + 0.0107 Pr)/(1 + 0.01 Pr) (Lienhard eq. 8.35); facing down: Nu = 0.475 Ra^(1/5).
             The characteristic length is area over perimeter. A cold surface swaps up and down.
             The face-down law (DOWN_COEFFICIENT, DOWN_EXPONENT) is the average of the Pr 0.71 integral-method results (disk, square, infinite strip) that Goldstein and Lau
             summarised (all their constants, heat and mass transfer, 0.44 to 0.527), read in
             Yovanovich and Jafarpur (1993, p 8, as the reviewed second-hand reading of research/convection-laws), with the exponent 1/5 that every
             published form read for the lower side of a hot plate has (Lienhard 2024 eq. 8.38, Fujii-Imura 0.58 on the width, 0.44 on A/P, and 8.39; VDI 0.486, Goldstein-Lau strip 0.524 for 40 < Ra < 8e3).
             It replaces the McAdams form 0.27 Ra^(1/4) (research/face-down-convection). The constant 0.52 of Incropera and DeWitt (range 1e4 to 1e9) is the
             same level within 9 % but could not be confirmed from an open source and is not used. The printed ranges are 40 to 8e3 (strip) and 1e4 to 1e9
             (not confirmed); api._solve_computed_h warns outside 1e2 to 1e9 on the face down.
             The 0.54 law is that of Lloyd and Moran (1974, not obtained; a mass-transfer correlation) via the textbooks; its published range on A/P is 2.2e4 to 8e6
             (quoted by Yovanovich and Jafarpur 1993, p 7). Boards up to about 100 x 80 mm at a 20 K rise are below that range, and from 60 mm up the coefficient exceeds the
             upper bound of Yovanovich and Jafarpur (1993, eq. 25, p 11) by 4 to 24 %; the board maximum moves by about 1 % (research/theory-sources 9.1). Documented limit, law unchanged.
             Above Ra 1e7 the branch is Lienhard (2024) eq. 8.35 (R, page image, printed p 435), 0.1401 Ra^(1/3) at Pr 0.71; it replaces the constant 0.15 that was from memory
             (7 % higher, a step of +6.4 % at Ra 1e7); the step is now -0.6 % (30.37 to 30.18). A PCB face reaches 1e7 only above A/P of about 0.15 m at a 30 K rise, so no board is affected.
             api._solve_computed_h warns on the top face outside 1e2 to 1e7: the range where this law and the Raithby-Hollands form printed by Lienhard (eq. 8.37) agree within about
             15 to 22 % (the program is the lower one below about Ra 2e3, the board reads hot there, and the higher one above it, +9 % at Ra 1e4 and +22 % at 1e7).
    @param t_surface Mean surface temperature in degC.
    @param t_ambient Air temperature in degC.
    @param length Characteristic length A/P in metres.
    @param facing_up True if the surface faces up.
    @return Tuple (h in W/m2K, Rayleigh number).
    """
    dt = t_surface - t_ambient
    props = air_properties(0.5 * (t_surface + t_ambient))
    ra = rayleigh(max(abs(dt), 1e-3), length, props)
    up = facing_up if dt >= 0 else not facing_up               # Buoyancy reverses for a surface colder than the air
    if up:
        if ra <= UP_LIMIT:
            nu = UP_COEFFICIENT * ra ** 0.25
        else:
            # Pr correction of the printed form; props["pr"] is the film Prandtl number
            nu = (TURBULENT_UP_COEFFICIENT * ra ** (1.0 / 3.0)
                  * (1.0 + TURBULENT_UP_PR[0] * props["pr"]) / (1.0 + TURBULENT_UP_PR[1] * props["pr"]))
    else:
        nu = DOWN_COEFFICIENT * ra ** DOWN_EXPONENT                  # Stable layer under the plate: exponent 1/5, not the McAdams 1/4
    return nu * props["k"] / length, ra


def h_natural_vertical(t_surface, t_ambient, height, form="general"):
    """!
    @brief Natural convection coefficient of a vertical plate (Churchill and Chu, two forms).
    @details "general" (the default, the full Ra range): Nu = (0.825 + 0.387 Ra^(1/6) / [1 + (0.492/Pr)^(9/16)]^(8/27))^2.
             "laminar" (the same authors' laminar form, meant for Ra < 1e9): Nu = 0.68 + 0.670 Ra^(1/4) / [1 + (0.492/Pr)^(9/16)]^(4/9).
             Churchill and Chu (1975) itself has not been opened. The general form equals the library `ht` (1.2.0) to machine precision; `ht` has no laminar
             form, whose Ra^(1/4) term equals the laminar boundary-layer solution of an isothermal plate (LeFevre's Prandtl fit) within 0.21 %, the 0.68 being
             the constant that Churchill and Chu give to cover very low Ra, not a leading-edge term (Lienhard eq. 8.13a; docs/validation.md section 22).
             The laminar form is +7 % of the general one at Ra 1e4, +2 % at 1e6, -5 % at 1e7 and -25 % at 1e9
             (research/effective-conductivity, README 4.7).
    @param t_surface Mean surface temperature in degC.
    @param t_ambient Air temperature in degC.
    @param height Plate height in metres.
    @param form "general" or "laminar".
    @return Tuple (h in W/m2K, Rayleigh number).
    @throws ValueError If the form is not one of the two.
    """
    if form not in NATURAL_FORMS:
        raise ValueError(f"natural convection form must be one of {NATURAL_FORMS}, not '{form}'")
    props = air_properties(0.5 * (t_surface + t_ambient))
    ra = rayleigh(max(abs(t_surface - t_ambient), 1e-3), height, props)
    if form == "laminar":
        nu = 0.68 + 0.670 * ra ** 0.25 / (1.0 + (0.492 / props["pr"]) ** (9.0 / 16.0)) ** (4.0 / 9.0)
    else:
        nu = (0.825 + 0.387 * ra ** (1.0 / 6.0) / (1.0 + (0.492 / props["pr"]) ** (9.0 / 16.0)) ** (8.0 / 27.0)) ** 2
    return nu * props["k"] / height, ra


def h_forced(t_surface, t_ambient, speed, length):
    """!
    @brief Forced convection coefficient of a flat plate parallel to the flow.
    @details Laminar Nu = 0.664 Re^(1/2) Pr^(1/3); above Re = 5e5 the mixed form Nu = (0.037 Re^(4/5) - 871) Pr^(1/3).
             The laminar mean value (Pohlhausen) is read in Lienhard and Lienhard, A Heat Transfer Textbook, p 311; Yovanovich (1993, eq. 26) is 3 % below it at Pr 0.71 and
             Yovanovich and Teertstra (2001, eq. 18) 11 to 14 % above it, 1 to 4 % above with 0.664 put in its place (research/theory-sources 9.1). Their 0.742 (eq. 17) is the coefficient
             of their linearised analytical model with an assumed C_T = 2.31, an approximation of the same flat-plate boundary layer 11.7 % above the exact 0.664 (Lienhard eq. 6.68, printed
             p 309, the exact similarity value, which is also their eq. 12); their CFD fits only the blending exponent. The uniform-flux mean is 0.688 (eq. 6.72), 3.6 % above 0.664, so 0.664
             is exact for the isothermal plate modelled and 3.6 % on the hot side of a uniform flux. Laminar plate range about 100 < Re < 1e5 (checked by api._solve_computed_h); the
             program stays laminar to 5e5 and has no lower bound, both errors under-state h.
    @param t_surface Mean surface temperature in degC.
    @param t_ambient Air temperature in degC.
    @param speed Free-stream air speed in m/s (0 gives 0).
    @param length Plate length along the flow in metres.
    @return h in W/m2K.
    """
    if speed <= 0.0:
        return 0.0
    props = air_properties(0.5 * (t_surface + t_ambient))
    re = speed * length / props["nu"]
    nu = 0.664 * math.sqrt(re) * props["pr"] ** (1.0 / 3.0) if re < 5e5 else (0.037 * re ** 0.8 - 871.0) * props["pr"] ** (1.0 / 3.0)
    return nu * props["k"] / length


def reynolds(t_surface, t_ambient, speed, length):
    """!
    @brief Reynolds number of the forced flow over a plate at the film temperature.
    @param t_surface Mean surface temperature in degC.
    @param t_ambient Air temperature in degC.
    @param speed Free-stream air speed in m/s.
    @param length Plate length along the flow in metres.
    @return Reynolds number (dimensionless), 0 when the speed is not positive.
    """
    if speed <= 0.0:
        return 0.0
    return speed * length / air_properties(0.5 * (t_surface + t_ambient))["nu"]


def h_radiation(t_surface, t_ambient, emissivity):
    """!
    @brief Linearised radiation coefficient to surroundings at the air temperature.
    @details h_r = eps sigma (Ts^2 + Ta^2)(Ts + Ta) with absolute temperatures. A view factor of 1 to surroundings at the
             ambient temperature is assumed (an enclosure or other hot boards would reduce it).
    @param t_surface Mean surface temperature in degC.
    @param t_ambient Surroundings temperature in degC.
    @param emissivity Hemispherical emissivity, 0 to 1.
    @return h in W/m2K.
    """
    ts, ta = t_surface + 273.15, t_ambient + 273.15
    return emissivity * SIGMA * (ts * ts + ta * ta) * (ts + ta)


def board_h(board, t_top, t_bottom):
    """!
    @brief Heat transfer coefficients of the top and bottom faces of a board from its cooling settings.
    @details Natural and forced convection are blended as (h_n^3 + h_f^3)^(1/3) (Churchill's rule for mixed convection; the paper, Churchill 1977, was not obtained),
             the calibration multiplier scales the convection only, and radiation is added. Orientation "horizontal" has the
             top face (layer 1) looking up and the bottom face looking down; "vertical" uses the plate correlation with the
             board height for both faces, in the form chosen by `natural_form` ("general" or "laminar"). A board mounted upside down is a board whose layers are numbered the other way round.
    @param board Board with h_mode, emissivity_top, emissivity_bottom, air_speed, orientation, natural_form and h_calibration.
    @param t_top Mean temperature of the top face in degC.
    @param t_bottom Mean temperature of the bottom face in degC.
    @return Tuple (h_top, h_bottom, info) with W/m2K and a dict of the parts (convection, radiation, Rayleigh numbers).
    """
    ta = board.ambient
    area, perim = board.width * board.height, 2.0 * (board.width + board.height)
    if board.has_outline():                              # Characteristic length of a non-rectangular board: its own area and perimeter
        o = board.outline
        area, perim = board.board_area(), float(np.hypot(*(np.roll(o, -1, axis=0) - o).T).sum())
    length = area / perim
    info = {}
    out = []
    # Layer 1 is the top face and looks up, the last layer looks down: the mounting is fixed by the layer numbering
    for name, ts, eps, up in (("top", t_top, board.emissivity_top, True), ("bottom", t_bottom, board.emissivity_bottom, False)):
        if board.orientation == "vertical":
            hn, ra = h_natural_vertical(ts, ta, board.height, getattr(board, "natural_form", "general"))
        else:
            hn, ra = h_natural_horizontal(ts, ta, length, up)
        hf = h_forced(ts, ta, board.air_speed, board.width)
        hc = board.h_calibration * (hn ** 3 + hf ** 3) ** (1.0 / 3.0)
        hr = h_radiation(ts, ta, eps)
        info[name] = {"convection": hc, "radiation": hr, "rayleigh": ra, "natural": hn, "forced": hf,
                      "reynolds": reynolds(ts, ta, board.air_speed, board.width)}
        out.append(hc + hr)
    return out[0], out[1], info
