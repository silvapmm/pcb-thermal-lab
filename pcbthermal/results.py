#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file results.py
@brief Result containers shared by the three solvers.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np

# ONE name per model, in two lengths, used by every view (the Simulation panel, the cards, tabs, tables, plot legends, the reports, the guide); the keys (fvm,
# lumped, ...) stay in the files and the API and are never shown. The short name is for a card, a tab, a table cell or a legend; the full name for the Models box,
# a list that has room, a sentence. Nothing else spells a model: tests/test_model_names.py scans the labels of the window against these two tables.
MODEL_LABELS = {"fvm": "FVM", "lumped": "LPTN", "analytic": "Analytic", "fdm": "FDM", "solid3d": "3D solid", "fem": "FEM"}
MODEL_FULL = {"fvm": "Finite volume (FVM)", "lumped": "Thermal network (LPTN)", "analytic": "Analytical (Fourier series)", "fdm": "Finite difference (FDM)",
              "solid3d": "3D solid (finite volumes)", "fem": "Finite elements (FEM)"}
# The same table: one short name per model for the whole program (the legends of the plots, the card of the map); an alias, not a second spelling
MODEL_SHORT = MODEL_LABELS


def short_name(key):
    """!
    @brief Short name of a model for a legend or a card.
    @param key Model key ("fvm", "lumped", ...).
    @return str, the key itself when unknown.
    """
    return MODEL_SHORT.get(key, key)

# The one disclaimer line of every report the program writes (text and Markdown reports, the on-screen Results summary, the CLI output, the JSON summary,
# the Power Calculator result): a design aid, never compared with a measured board. Reports import this constant; none words it again.
DISCLAIMER = ("PCB Thermal Lab is a design aid. Its models have not yet been compared with measurements of a real board: "
              "validate critical designs by measurement.")


def model_label(key):
    """!
    @brief Name of a model for the results views and the plots.
    @param key Model key (fvm, lumped, analytic, fdm, solid3d, fem).
    @return The display name, or the key itself when it is not a known model.
    """
    return MODEL_LABELS.get(key, key)


def model_order(keys, reference=None):
    """!
    @brief The models in the order of the tables and charts that compare them: the reference first, the others in the program order (the order of MODEL_LABELS).
    @param keys Model keys that have something to show.
    @param reference Key of the reference model (None: none is moved to the front).
    @return List of keys; a key the program does not know goes last, in the order given.
    """
    order = list(MODEL_LABELS)
    rank = lambda k: order.index(k) if k in order else len(order)
    rest = sorted((k for k in keys if k != reference), key=rank)           # sorted is stable: unknown keys keep their order
    return ([reference] if reference in keys else []) + rest


def model_color(key):
    """!
    @brief Colour of a model in the comparison charts: one fixed entry of the default matplotlib cycle per model, in the program order, whatever other models ran.
    @param key Model key.
    @return Colour name ("C0" to "C5"; "C6" for an unknown key).
    """
    order = list(MODEL_LABELS)
    return f"C{order.index(key) if key in order else len(order)}"


def model_full_label(key):
    """!
    @brief Full name of a model (the one of the Models box without its role words).
    @param key Model key (fvm, lumped, analytic, fdm, solid3d, fem).
    @return The full name, or the key itself when it is not a known model.
    """
    return MODEL_FULL.get(key, key)


@dataclass
class SteadyResult:
    """!
    @brief Steady-state solution of one model.
    @details Temperatures are in degC. T is None for models that do not resolve a field.
    """
    model: str                                   # "fvm", "lumped" or "analytic"
    ambient: float                               # Ambient temperature (degC)
    power_in: float                              # Total injected power (W)
    t_max: float                                 # Hottest node of the board (degC): the copper node of a part, not its face; the face value over bare laminate is in analysis.heater_stats (t_max of a part)
    t_min: float                                 # Minimum temperature (degC)
    t_mean: float                                # Area-weighted mean temperature (degC)
    layer_mean: List[float]                      # Mean temperature of every layer (degC)
    t_max_location: Optional[tuple] = None       # (layer, x_m, y_m) of the hottest cell
    T: Optional[np.ndarray] = None               # Field of shape (layers, ny, nx), degC
    dx: float = 0.0                              # Cell size along x (m)
    dy: float = 0.0                              # Cell size along y (m)
    power_out: Dict[str, float] = field(default_factory=dict)  # Heat leaving by path (W)
    residual: float = 0.0                        # Relative residual of the linear system
    extras: Dict[str, float] = field(default_factory=dict)     # Model specific numbers
    arrays: Dict[str, np.ndarray] = field(default_factory=dict)  # Model specific profiles for plots
    warnings: List[str] = field(default_factory=list)          # Validity warnings for the user
    grid: str = "cells"                          # "cells": T holds cell values; "nodes": T holds values at grid points (FDM)
    equivalent_scale: Optional[float] = None     # s of Problem.equivalent_rectangle when the model ran on the rectangle of the same area of an outline board (T is stretched back by 1/s onto the box); None otherwise

    def coords(self):
        """!
        @brief Positions of the samples of T along x and y.
        @return Tuple (xs, ys) in metres: cell centres for a cell field, grid points (starting at 0) for a node field.
        """
        ny, nx = self.T.shape[1:]
        off = 0.0 if self.grid == "nodes" else 0.5
        return (np.arange(nx) + off) * self.dx, (np.arange(ny) + off) * self.dy

    @property
    def delta_t(self):
        """!
        @brief Maximum temperature rise above ambient.
        @return Rise in kelvin.
        """
        return self.t_max - self.ambient

    @property
    def r_theta(self):
        """!
        @brief Thermal resistance from the hottest point to ambient.
        @return Resistance in K/W (0 if no power is injected).
        """
        return self.delta_t / self.power_in if self.power_in > 0 else 0.0

    @property
    def balance_error(self):
        """!
        @brief Relative energy-balance error, (power out - power in) / power in.
        @return Dimensionless error (0 means perfectly conservative).
        """
        if self.power_in <= 0 or not self.power_out:
            return 0.0
        return (sum(self.power_out.values()) - self.power_in) / self.power_in

    def summary(self):
        """!
        @brief Flat dictionary of the main numbers, ready for JSON or a table.
        @return Dict of floats and strings.
        """
        s = {
            "model": self.model,
            "power_in_w": self.power_in,
            "t_max_c": self.t_max,
            "t_mean_c": self.t_mean,
            "t_min_c": self.t_min,
            "delta_t_k": self.delta_t,
            "r_theta_k_per_w": self.r_theta,
            "energy_balance_error": self.balance_error,
            "residual": self.residual,
        }
        for i, t in enumerate(self.layer_mean):
            s[f"layer{i + 1}_mean_c"] = t
        for k, v in self.power_out.items():
            s[f"power_out_{k}_w"] = v
        s.update(self.extras)
        return s


@dataclass
class TransientResult:
    """!
    @brief Time history of a transient FVM run.
    """
    times: np.ndarray                            # Output times (s)
    t_max: np.ndarray                            # Maximum temperature at every output time (degC)
    t_mean: np.ndarray                           # Mean temperature at every output time (degC)
    frames: np.ndarray                           # Fields, shape (n_out, layers, ny, nx), degC
    steady_t_max: float                          # Steady-state maximum for reference (degC)
    ambient: float                               # Ambient temperature (degC)
    grid: str = "cells"                          # "cells" or "nodes": what the frames hold (nodes for the finite-difference model)
    warnings: List[str] = field(default_factory=list)   # Limits of the model met by this run (the Analytic with a heatsink); empty for the FVM and FDM
    # Optional additions of a model that has more to say (the FEM): empty for the FVM, FDM and Analytic, never written to a project file. `arrays["T_surface"]` is reserved for the
    # surface read-out of the transient, shape (len(times), 2, ny, nx) aligned with `times` (not filled by any model yet); `extras` holds numbers and series of the run
    arrays: Dict[str, np.ndarray] = field(default_factory=dict)
    extras: Dict[str, object] = field(default_factory=dict)

    def time_constant(self):
        """!
        @brief Time at which the maximum temperature rise reaches 63.2 % of the steady rise.
        @return Time in seconds, or nan if the run is too short to reach it.
        """
        target = self.ambient + 0.632 * (self.steady_t_max - self.ambient)
        above = np.where(self.t_max >= target)[0]
        if len(above) == 0 or above[0] == 0:
            return float("nan")
        k = above[0]
        # Linear interpolation between the two bracketing samples
        t0, t1 = self.times[k - 1], self.times[k]
        y0, y1 = self.t_max[k - 1], self.t_max[k]
        return float(t0 + (target - y0) / (y1 - y0) * (t1 - t0))
