#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file api.py
@brief Public entry point: SolverOptions in, Simulation out.

@details One call runs any combination of the three models on a Problem and returns a
Simulation object that holds the results, the timings and helpers to compare, export and
plot them:

    from pcbthermal import Problem, simulate, SolverOptions

    p = Problem.new(width_mm=100, height_mm=80, layers=4)
    p.add_full_copper().add_heater(1, 4.0, rect=(30, 35, 40, 45), name="U1", theta=8.0)
    sim = simulate(p, SolverOptions(models=("fvm", "lumped"), cell_mm=1.0))
    print(sim.to_markdown())
    sim.save("results")
"""

import csv
import json
import math

import numpy as np
import os
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, Optional, Tuple

import copy
import math

from . import __version__, analytic, blocks, convection, copper, fdm, fem, femcore, fvm, laminate, lumped, memory, profiles, solid3d, thickness
from .analysis import block_stats, part_split, heater_stats, hotspots, point_max as analysis_point_max, zone_stats
from . import defaults
from . import uicontext
from .checks import ALERT, check_fin_channels, check_input, is_fem_left_out, check_low_rayleigh, check_lumped_zones, check_thick_plates, warn, warning_severity
from .model import Problem
from .results import DISCLAIMER, MODEL_LABELS as RESULT_MODEL_LABELS, SteadyResult, model_order
from .numfmt import num, signed_fixed

MODEL_NAMES = ("fvm", "lumped", "analytic")
COMPARISON_MODELS = ("fdm", "solid3d", "fem")   # Models off by default; the reference of the decisions is the first ticked of MODEL_NAMES + COMPARISON_MODELS (a main model when one runs)
SKIPPABLE_MODELS = ("solid3d", "fem")           # Steady-state comparison models that may be left out of a run (too large, no mesh, no pyamg) when other models are ticked
RECTANGLE_ONLY = ("lumped", "analytic")           # Models that need a rectangular board: for an outline they run on the rectangle of the same area
TIME_MODELS = MODEL_NAMES + ("fdm",)             # Models that can be the REFERENCE of the time decisions (the FEM runs in time but is never the reference; the 3D solid is steady only)
TIME_RUN_MODELS = TIME_MODELS + ("fem",)         # Models that run the power profiles (the comparison FEM since 2.9.0, DESIGN.md 14.4)
INTEGER_COUNT_KEYS = ("lumped_rings", "laminate_n_max", "fem_gap_elements")   # Counts of SolverOptions that a JSON file may hold as an integer-valued float


def integer_count(value):
    """!
    @brief The count read from a JSON file: an integer-valued float (10.0, as some writers give it) becomes the int; anything else is returned as is.
    @param value The value read (count, dimensionless).
    @return int for an integer-valued float, otherwise the value unchanged (SolverOptions.validate then judges it).
    """
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


@dataclass
class SolverOptions:
    """!
    @brief Every solver setting in one validated, JSON-serialisable object.
    """
    models: Tuple[str, ...] = MODEL_NAMES        # Models to run, any subset of MODEL_NAMES
    cell_mm: float = 1.0                         # FVM cell size and sampling grid of the others (mm)
    linear_solver: str = "direct"                # FVM solver: "direct" (sparse LU), "cg" or "sor" (comparison)
    lumped_rings: int = 10                       # Rings per heater network in the lumped model
    analytic_modes: int = 300                    # Cosine modes per direction in the analytic model
    analytic_local_corrections: bool = True      # Treat vias and heatsinks locally (Green's function update)
    hotspot_c: float = 100.0                     # Temperature limit used for hotspot detection (°C)
    steady_power: str = "average"                # Power of heaters with a profile in the steady models: "average" or "peak"
    laminate_s_max_mm: float = 0.4               # Longest sub-gap of the laminate between two copper nodes in mm (FVM and FDM; laminate.py)
    laminate_n_max: int = 4                      # Most sub-gaps in one gap, count (1 turns the cutting off; the error against a resolved 3D solid falls as 1/n); a gap gets min(n_max, ceil(d / s_max)), so a larger n_max needs a smaller s_max
    fem_gap_elements: int = 6                    # Finite-element mesh: elements across every dielectric gap, count (2 to 24; femmesh.py)
    fem_refine: float = 2.0                      # Finite-element mesh: ratio of the cell to the fine element near the heaters and via patches (1 to 4)
    # A machine preference (Preferences, solver.memory_fraction), not part of a project: never saved in the project file, and an old file that has the key ignores it
    memory_fraction: float = field(default_factory=memory.default_fraction)   # Share of the physical memory a solve may use; a run above it is refused (memory.py)
    profile: profiles.ProfileOptions = field(default_factory=profiles.ProfileOptions)   # Time-simulation settings
    # The front end that launched the run, which decides how the warnings name the controls ('gui' the window, 'cli' the command line and the API); never saved in a project
    ui: str = "cli"

    def validate(self):
        """!
        @brief Check the values.
        @throws ValueError If a value is out of range or a model name is unknown.
        """
        bad = [m for m in self.models if m not in MODEL_NAMES + COMPARISON_MODELS]
        if bad or not self.models:
            raise ValueError(f"models must be a non-empty subset of {MODEL_NAMES + COMPARISON_MODELS}, got {self.models}")
        if not 0.05 <= self.cell_mm <= 50:
            raise ValueError("cell_mm must be between 0.05 and 50")
        if self.linear_solver not in ("direct", "cg", "sor"):
            raise ValueError("linear_solver must be 'direct', 'cg' or 'sor'")
        # The same rule as the Lumped entry points (lumped.check_rings): an integer count of at least 3, so a bad file is refused when it opens, not when it runs
        try:
            lumped.check_rings(self.lumped_rings)
        except ValueError:
            raise ValueError(f"lumped_rings must be an integer >= {lumped.RINGS_MIN}, got {self.lumped_rings!r}") from None
        if self.analytic_modes < 20:
            raise ValueError("analytic_modes must be >= 20")
        if self.ui not in uicontext.UIS:
            raise ValueError(f"ui must be one of {uicontext.UIS}")
        if self.steady_power not in ("average", "peak"):
            raise ValueError("steady_power must be 'average' or 'peak'")
        if not memory.MIN_FRACTION <= self.memory_fraction <= memory.MAX_FRACTION:
            raise ValueError(f"memory_fraction must be between {memory.MIN_FRACTION} and {memory.MAX_FRACTION}")
        if not 0.05 <= self.laminate_s_max_mm <= 5.0:
            raise ValueError("laminate_s_max_mm must be between 0.05 and 5")
        if not isinstance(self.laminate_n_max, int) or isinstance(self.laminate_n_max, bool) or not 1 <= self.laminate_n_max <= 16:
            raise ValueError("laminate_n_max must be an integer between 1 and 16")
        if not isinstance(self.fem_gap_elements, int) or isinstance(self.fem_gap_elements, bool) or not 2 <= self.fem_gap_elements <= 24:
            raise ValueError("fem_gap_elements must be an integer between 2 and 24")
        if isinstance(self.fem_refine, bool) or not isinstance(self.fem_refine, (int, float)) or not 1.0 <= self.fem_refine <= 4.0:
            raise ValueError("fem_refine must be a number between 1 and 4")
        self.profile.validate()

    def fem_params(self):
        """!
        @brief The two numbers of the finite-element mesh, for femmesh and memory.check.
        @return Tuple (elements across a dielectric gap, refinement ratio).
        """
        return self.fem_gap_elements, float(self.fem_refine)

    def laminate_params(self):
        """!
        @brief The two numbers of the laminate rule in SI units, for laminate.using().
        @return Tuple (s_max in m, n_max).
        """
        return self.laminate_s_max_mm * 1e-3, self.laminate_n_max

    def to_dict(self):
        """!
        @brief JSON-ready dictionary.
        @return Dict of the options.
        """
        d = asdict(self)
        d.pop("memory_fraction", None)                  # The memory limit belongs to the machine, not to the project
        d.pop("ui", None)                               # The front end belongs to the session, not to the project
        # The laminate numbers are saved only when they are not the default, so that projects of the earlier versions are written as before
        for key, default in (("laminate_s_max_mm", 0.4), ("laminate_n_max", 4), ("fem_gap_elements", 6), ("fem_refine", 2.0)):
            if d.get(key) == default:
                d.pop(key, None)
        # The FEM is a comparison model that the v2.7.1 reader does not know: a "models" list that names it is refused there (the whole project does not open), so it is saved
        # under a key that older readers drop ("comparison_models"), and "comparison_only" says that it was the only model (the older reader then runs the FVM).
        models = [m for m in self.models if m != "fem"]
        if "fem" in self.models:
            d["comparison_models"] = ["fem"]
            if not models:
                d["comparison_only"] = True
                models = ["fvm"]
        d["models"] = models
        d["profile"] = self.profile.to_dict()
        return d

    @classmethod
    def from_dict(cls, data):
        """!
        @brief Build options from a dictionary, ignoring unknown keys.
        @param data Dict as produced by to_dict.
        @return Validated SolverOptions.
        """
        known = {k: v for k, v in (data or {}).items() if k in cls.__dataclass_fields__ and k not in ("memory_fraction", "ui")}   # Old files may hold the key: ignored
        if "models" in known:
            known["models"] = tuple(known["models"])
        comp = (data or {}).get("comparison_models")
        if comp is not None:
            # The key of the FEM (see to_dict): a list of the comparison models that the v2.7.1 reader does not know; anything else is a malformed file
            if not isinstance(comp, (list, tuple)) or any(not isinstance(m, str) or m not in ("fem",) for m in comp):
                raise ValueError("comparison_models must be a list whose items are 'fem'")
            only = (data or {}).get("comparison_only", False)
            if not isinstance(only, bool):
                raise ValueError("comparison_only must be true or false")
            if "fem" in comp:
                base = tuple(known.get("models", MODEL_NAMES))
                known["models"] = ("fem",) if only else tuple(m for m in base if m != "fem") + ("fem",)
        known["profile"] = profiles.ProfileOptions.from_dict(known.get("profile"))
        # A JSON writer may give the count as 8.0: an integer-valued float is the integer (any other float still fails validation). lumped_rings too: a file
        # with 10.0 ran before the rings guard of 2.9.0 and must still run, as 10
        for key in INTEGER_COUNT_KEYS:
            if key in known:                                    # An absent key keeps the default of the dataclass
                known[key] = integer_count(known[key])
        o = cls(**known)
        o.validate()
        return o


def surface_report_lines(res):
    """!
    @brief The lines of the report and of the Results summary that give the surface read-out beside the column one (always, for every steady FVM or FDM result).
    @details No threshold: a thin-copper board prints the same two numbers at one decimal and the difference in K and in % of the rise ('+0.003 K, +0.005 %'), which tells the reader
             that a thermocouple on the copper and the column agree there. On a patterned board the difference of the whole face includes the rise across the bare laminate under a
             source (the laminate face term), so it can be 1 to 4 K on 35 um copper; the line says so.
    @param res A SteadyResult.
    @return List of strings, one per face that has a surface (empty for a model or a result without the arrays: the LPTN and the transient).
    """
    out = []
    for face, key, name in ((0, "t_max_surface_top", "top"), (1, "t_max_surface_bottom", "bottom")):
        if "T_surface" in res.arrays and key not in res.extras and thickness.surface_na_reason(res, face):
            out.append(f"Hottest surface ({name}): n/a ({thickness.surface_na_reason(res, face)})")      # The Analytic under a part over absent copper: the reason, never a number
            continue
        if key not in res.extras or "T_surface" not in res.arrays:
            continue
        surf = float(res.extras[key])
        flagged = bool(np.asarray(res.arrays["T_surface_flag"])[face].any())
        # The face is compared with the column of ITS layer (top: layer 1, bottom: the last layer), not with the board maximum
        layer = 0 if face == 0 else res.T.shape[0] - 1
        col = float(np.nanmax(res.T[layer]))
        rise = max(res.t_max - res.ambient, 1e-9)
        diff = surf - col
        # The FEM resolves the surface with its elements, the 3D solid with copper slabs computes it, the others (FVM, FDM, Analytic, the 3D solid on one slab) estimate it from the heat fluxes
        how = thickness.surface_how(res, flagged, face)
        patterned = "face_peak" in res.arrays and float(np.nanmax(res.arrays["face_peak"][layer])) > 0
        out.append(f"Hottest surface ({name}): {surf:.1f} °C ({how}; "
                   f"the column mean read-out of layer {layer + 1} peaks at {col:.1f} °C; the surface is {signed_fixed(diff, 3)} K, {signed_fixed(100 * diff / rise, 3)} % of the rise"
                   + ("; the difference includes the rise across the bare laminate under a source where copper is absent" if patterned else "") + ")")
    return out


BALANCE_FLOOR_PERCENT = 0.005    # Below this the energy balance reads "0.00 %": round-off noise of the solver (1e-13 and the like) is not a result


def balance_text(value):
    """!
    @brief The energy balance of a model as a percentage with a floor, so that round-off noise reads as zero.
    @param value Relative balance (power out - power in) / power in, dimensionless.
    @return str Such as "0.00 %", "+0.31 %" or "-1.25 %".
    """
    pc = 100.0 * float(value)
    if not math.isfinite(pc):
        return "n/a"
    return "0.00 %" if abs(pc) < BALANCE_FLOOR_PERCENT else f"{pc:+.2f} %"


@dataclass(frozen=True)
class SummaryColumn:
    """!
    @brief One column of the models table: the single definition behind the window, the text report and the Markdown report.
    @details `title`, `unit` and `readout` build the header: two lines in the window and the text report ("Tmax °C" over "(column)"), one line in Markdown
             ("Tmax [°C] (column)"). `{ref}` in the title is replaced by the name of the reference model.
    """
    key: str                                  # Key of the row dict of Simulation.table()
    title: str                                # Quantity, for example "Tmax"; "{ref}" stands for the reference model
    unit: str                                 # Unit, for example "°C" (empty for a quantity written with its own unit)
    readout: str                              # Read-out the number is taken from, for example "column" (empty when not a temperature of a field)
    fmt: Callable                             # (row dict, reference model key) -> str
    tip: str                                  # Tooltip of the header in the window
    left: bool = False                        # True: left-aligned (the model name)

    def header_lines(self, ref_label):
        """!
        @brief The header as the lines of the window and of the text report.
        @param ref_label Name of the reference model (for example "FVM").
        @return List of one or two str.
        """
        first = (self.title.format(ref=ref_label) + (f" {self.unit}" if self.unit else "")).strip()
        return [first] + ([f"({self.readout})"] if self.readout else [])

    def header_markdown(self, ref_label):
        """!
        @brief The header on one line, with the unit in brackets.
        @param ref_label Name of the reference model.
        @return str.
        """
        return self.title.format(ref=ref_label) + (f" [{self.unit}]" if self.unit else "") + (f" ({self.readout})" if self.readout else "")


def _err_text(r, ref):
    """!
    @brief Cell of the error column: the reference model reads "reference", the others the error of the rise in percent.
    @param r Row dict of Simulation.table().
    @param ref Key of the reference model.
    @return str.
    """
    return "reference" if r["model"] == ref else f"{r['error_vs_reference'] * 100:+.1f} %"


SURFACE_TIP = ("Surface read-out: the hottest point of the TOP face of the copper (an estimate from the heat fluxes for the FVM and the FDM, resolved by the elements for the FEM; through copper up to 105 µm one element, so its small surface-column difference reads about a third low under a small part). "
               "It is a view of the same solution, not another model; the LPTN has no surface read-out (n/a: it has no heat flux through the face, only a measured upper value for the "
               "through-thickness term is in the part table), and the Analytic and the 3D solid give an estimate or a computed value as their row says in the report. The bottom face and the "
               "hottest mesh node of the FEM are in the report.")
SUMMARY_COLUMNS = (
    SummaryColumn("model", "Model", "", "", lambda r, ref: r["model"], "The model; the reference model (FVM when it runs) is the one the errors are measured against.", left=True),
    SummaryColumn("t_max_c", "Tmax", "°C", "column", lambda r, ref: f"{r['t_max_c']:.2f}",
                  "Column read-out: the hottest layer-mean value (the copper layer averaged through its thickness) over every copper layer and every cell inside the outline; "
                  "metal blocks are not counted. For the LPTN model it is the peak of the ring network at the heater (a column value, not the maximum of a map)."),
    SummaryColumn("t_max_surface_c", "Tmax", "°C", "surface", lambda r, ref: "n/a" if r.get("t_max_surface_c") is None else f"{r['t_max_surface_c']:.2f}", SURFACE_TIP),
    SummaryColumn("t_mean_c", "Tmean", "°C", "all layers", lambda r, ref: f"{r['t_mean_c']:.2f}",
                  "Column read-out: the mean over all copper layers together (every layer counts equally; inside a layer the cells are weighted by the area inside the outline); "
                  "metal blocks are not counted. On a board with inner planes it mixes the hot outer layer with the cool planes."),
    SummaryColumn("delta_t_k", "ΔT", "K", "", lambda r, ref: f"{r['delta_t_k']:.2f}", "Rise of the column Tmax above the ambient: Tmax - ambient, a difference, in kelvin."),
    SummaryColumn("r_theta_k_per_w", "Rθ", "K/W", "", lambda r, ref: f"{r['r_theta_k_per_w']:.3f}",
                  "Board resistance, ΔT / power: from the hottest column value to the air. It is not a junction value (junction temperatures are in the Components tab)."),
    SummaryColumn("power_in_w", "Power", "W", "", lambda r, ref: f"{r['power_in_w']:.3f}", "Power injected by the heaters in this run."),
    SummaryColumn("energy_balance", "Balance", "", "", lambda r, ref: balance_text(r["energy_balance"]),
                  "Energy balance, (power out - power in) / power in, in percent; below 0.005 % it reads 0.00 % (round-off). The raw value is in the tooltip of the cell and in summary.json."),
    SummaryColumn("error_vs_reference", "Error vs {ref}", "", "of ΔT", _err_text,
                  "Error of the rise ΔT of this model against the reference model: ΔT / ΔT(reference) - 1, in percent. It is the error of the rise, not of Tmax."),
    SummaryColumn("seconds", "Time", "s", "", lambda r, ref: f"{r['seconds']:.2f}", "Wall-clock time of the solve."),
)


@dataclass
class Simulation:
    """!
    @brief Outcome of simulate(): the problem, the options, one result per model and the timings.
    """
    problem: Problem
    options: SolverOptions
    results: Dict[str, SteadyResult] = field(default_factory=dict)
    seconds: Dict[str, float] = field(default_factory=dict)
    problem_warnings: list = field(default_factory=list)       # Validity checks of the input (see checks.py)
    decisions: list = field(default_factory=list)              # profiles.HeaterDecision per heater (power profiles)
    profile_results: Dict[str, profiles.ProfileResult] = field(default_factory=dict)   # Time simulation per model
    profile_reference: str = ""                                # Model whose step response made the decisions
    profile_error: str = ""                                    # Why the time simulation was not run, if it was not
    step_response: Optional[profiles.StepResponse] = None      # Step responses behind the decisions
    h_used: Dict[str, tuple] = field(default_factory=dict)     # (h_top, h_bottom) per model when h is computed
    effective_problem: Optional[Problem] = None                # Problem with the computed h as typed values (computed mode)
    power_used: Dict[str, list] = field(default_factory=dict)  # Powers dissipated per heater and model when a power temperature coefficient is set
    part_warnings: list = field(default_factory=list)          # Junction limits, implausible theta, thermal runaway (after the solves)

    @property
    def warnings(self):
        """!
        @brief Every warning: input checks first, then those of each model.
        @return List of strings.
        """
        # A plain string (the notes of the models, the guard messages) gets its severity here, so that every line of the summary has one
        out = [w if getattr(w, "severity", None) else warn(str(w), warning_severity(w)) for w in list(self.problem_warnings) + list(self.part_warnings)]
        for name, r in self.results.items():
            out += [warn(f"{RESULT_MODEL_LABELS.get(name, name)}: {w}", warning_severity(w)) for w in r.warnings]
        for name, r in self.profile_results.items():
            out += [warn(f"{RESULT_MODEL_LABELS.get(name, name)} (time simulation): {w}", warning_severity(w)) for w in r.warnings]
        if self.profile_error:
            out.append(warn(f"time simulation not run: {self.profile_error}", ALERT))
        return out

    @property
    def reference(self):
        """!
        @brief The most trustworthy result available (FVM if it was run).
        @return SteadyResult.
        """
        return self.results.get("fvm") or next(iter(self.results.values()))

    def heater_rows(self):
        """!
        @brief Heater and junction statistics of the reference model, with the powers actually dissipated.
        @return List of dicts of analysis.heater_stats (empty without a field).
        """
        ref = self.reference
        if ref.T is None:
            return []
        return heater_stats(ref, self.problem, self.power_used.get(ref.model))

    def table(self):
        """!
        @brief One row per model, with the error against the reference model.
        @return List of dicts.
        """
        ref = self.reference
        rows = []
        for name, r in self.results.items():
            err = (r.delta_t / ref.delta_t - 1.0) if ref.delta_t > 0 else 0.0
            # The top-face peak of the surface read-out (FVM, FDM and FEM); None for the models that have none
            surf = float(r.extras["t_max_surface_top"]) if "T_surface" in r.arrays and r.extras.get("t_max_surface_top") is not None else None
            rows.append({"model": name, "t_max_c": r.t_max, "t_max_surface_c": surf, "t_mean_c": r.t_mean, "delta_t_k": r.delta_t,
                         "r_theta_k_per_w": r.r_theta, "power_in_w": r.power_in,
                         "energy_balance": r.balance_error, "error_vs_reference": err,
                         "seconds": self.seconds.get(name, 0.0), "warnings": len(r.warnings)})
        return rows

    def part_models(self):
        """!
        @brief Models that contribute a column to the parts table: the steady results with a field, the reference first and the others in the program order.
        @details The program order is that of results.MODEL_LABELS (FVM, LPTN, Analytic, FDM, 3D solid, FEM); a model that was not run is simply absent. The profile (time)
                 results never appear: the parts table is a steady-state one for every model (the FEM also runs in time since 2.9.0, in the profile tab).
        @return List of model keys (empty when the reference has no field).
        """
        ref = self.reference
        if ref.T is None:
            return []
        return model_order([k for k, r in self.results.items() if r.T is not None], ref.model)

    def part_comparison(self):
        """!
        @brief The temperature under every part in every model: the one definition behind the Models tab, the report block and the CSV file.
        @details Each value is that model's `analysis.heater_stats` row of the part (column read-out: the hottest point and the mean under the footprint, degC) computed with the
                 power the model dissipated (`power_used`, which differs from the typed power with a power temperature coefficient). The reference column therefore equals
                 the Components table by construction. A value that is not finite is None ("n/a" in the views). The LPTN has one node per part (two, the core and the rest, for a part over a group
                 of vias, docs/theory.md 5.2): its part mean is that node painted under the part (the area mean of the two), and its part maximum the network's own peak of the
                 part (`heater_peak`: the node plus the peak term plus the rise of the other parts at its centre, never below the drawn field; docs/theory.md 5). No model is run here and no number of a model changes.
        @return dict: "reference" (key), "models" (keys, reference first), "parts" (one dict per part: name, layer (1-based), power_w (reference model, W), power_by_model {model: W},
                "t_max" and "t_mean" {model: degC or None}, "t_max_delta" and "t_mean_delta" {model: K from the reference, None for the reference itself or without a value}),
                "board" ({model: (t_max, t_mean)}, the whole-board numbers of the Summary, used by the chart).
        """
        models = self.part_models()
        out = {"reference": models[0] if models else self.reference.model, "models": models, "parts": [], "board": {}}
        if not models:
            return out
        stats = {m: heater_stats(self.results[m], self.problem, self.power_used.get(m)) for m in models}
        out["board"] = {m: (float(self.results[m].t_max), float(self.results[m].t_mean)) for m in models}

        def finite(v):
            return float(v) if v is not None and np.isfinite(v) else None

        for k in range(len(self.problem.heaters)):
            part = {"name": stats[models[0]][k]["name"], "layer": stats[models[0]][k]["layer"], "power_w": stats[models[0]][k]["power_w"],
                    "power_by_model": {m: stats[m][k]["power_w"] for m in models}, "t_max": {}, "t_mean": {}, "t_max_delta": {}, "t_mean_delta": {}}
            for key in ("t_max", "t_mean"):
                vals = {m: finite(stats[m][k][key]) for m in models}
                part[key] = vals
                ref_v = vals[models[0]]
                part[key + "_delta"] = {m: (None if m == models[0] or vals[m] is None or ref_v is None else vals[m] - ref_v) for m in models}
            out["parts"].append(part)
        return out

    def part_comparison_rows(self, cmp=None):
        """!
        @brief The parts table as flat rows, two per part (Tmax, then Tmean): the form of the CSV file and of the text block.
        @param cmp The result of `part_comparison()` when the caller already has it (None: computed here; every part of every model is read again, which on a large board is not free).
        @return List of dicts: part, layer, power_w (reference model, W), reading ("Tmax" or "Tmean", column), values {model: degC or None}, deltas {model: K from the reference or None}.
        """
        cmp = self.part_comparison() if cmp is None else cmp
        rows = []
        for part in cmp["parts"]:
            for reading, key in (("Tmax", "t_max"), ("Tmean", "t_mean")):
                rows.append({"part": part["name"], "layer": part["layer"], "power_w": part["power_w"], "reading": reading,
                             "values": part[key], "deltas": part[key + "_delta"]})
        return rows

    def part_comparison_lines(self):
        """!
        @brief The text block "Parts by model" of the report (empty when there is no part or only one model).
        @return List of strings.
        """
        cmp = self.part_comparison()
        models = cmp["models"]
        if not cmp["parts"] or len(models) < 2:
            return []
        label = lambda m: RESULT_MODEL_LABELS.get(m, m)
        lines = [f"Parts by model (steady state, column read-out; hottest point and mean under each part, °C; difference from the reference {label(cmp['reference'])} in K):"]
        for r in self.part_comparison_rows(cmp):
            cells = []
            for m in models:
                v, d = r["values"][m], r["deltas"][m]
                cells.append(f"{label(m)} {'n/a' if v is None else f'{v:.2f}'}" + (f" ({d:+.2f})" if d is not None else (" (reference)" if m == models[0] else "")))
            # Worded "hottest point" and "mean", not Tmax and Tmean: those are the headers of the models table, which the on-screen report leaves out
            lines.append(f"  {r['part']} ({r['power_w']:.2f} W) {'hottest point' if r['reading'] == 'Tmax' else 'mean'}: " + ", ".join(cells))
        return lines

    def write_statistics_csv(self, path_of):
        """!
        @brief Write the tables of the Components page of the reference model to CSV files: hotspots, zones and parts, each temperature under the name of its read-out.
        @details One file per table, only when it has rows: `hotspots_<model>.csv`, `zones_<model>.csv`, `parts_<model>.csv` (<model> is the key of the reference model). Every
                 temperature column names its read-out in the header, with its unit: `_column_c` (the layer mean through the copper), `_surface_c` (the outer face of the copper, where
                 the model has one; blank otherwise) and `_point_c` (the hottest mesh node, the FEM only). In the hotspot and part files the surface and the point are the maxima over the hot
                 area or the footprint (`T_max_surface_c`, `T_max_point_c`). `model` is the first column, `surface_kind` says how the surface
                 was obtained (estimate, computed, resolved). The hotspot table is the one of the report: the same points, the same column values.
        @param path_of Function name -> path that creates the file name in the output folder and records it (as the local `path` of `save`).
        @return List of the paths written (empty without a reference field).
        """
        ref = self.reference
        if ref.T is None:
            return []
        out = []
        blank = lambda v, nd=4: "" if v is None else round(float(v), nd)
        hs = hotspots(ref, self.options.hotspot_c)
        if hs:
            p = path_of(f"hotspots_{ref.model}.csv")
            out.append(p)
            with open(p, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["model", "rank", "layer", "x_mm", "y_mm", "area_mm2", "T_max_column_c", "T_max_surface_c", "surface_kind", "T_max_point_c"])
                for k, h in enumerate(hs):
                    w.writerow([ref.model, k + 1, h["layer"], round(h["x_mm"], 4), round(h["y_mm"], 4), round(h["area_mm2"], 4), round(h["t_max"], 4),
                                blank(h["t_surface"]), h["surface_kind"] or "", blank(h["t_point"])])
        zs = zone_stats(ref, self.problem)
        if zs:
            p = path_of(f"zones_{ref.model}.csv")
            out.append(p)
            with open(p, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["model", "zone", "layer", "T_mean_column_c", "T_max_column_c", "T_min_column_c", "T_mean_surface_c", "T_max_surface_c", "surface_kind"])
                for z in zs:
                    w.writerow([ref.model, z["name"], z["layer"], round(z["t_mean"], 4), round(z["t_max"], 4), round(z["t_min"], 4),
                                blank(z["t_mean_surface"]), blank(z["t_max_surface"]), z["surface_kind"] or ""])
        rows = self.heater_rows()
        if rows:
            p = path_of(f"parts_{ref.model}.csv")
            out.append(p)
            with open(p, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["model", "part", "layer", "power_w", "T_mean_column_c", "T_max_column_c", "T_mean_surface_c", "T_max_surface_c", "surface_kind", "T_max_point_c",
                            "T_junction_c", "margin_k", "power_limit_w"])
                for h, pt in zip(rows, self.part_points()):
                    kind = thickness.surface_kind(ref, 0 if h["layer"] == 1 else 1) if "t_max_surface" in h else ""
                    w.writerow([ref.model, h["name"], h["layer"], round(h["power_w"], 6), round(h["t_mean"], 4), round(h["t_max"], 4),
                                blank(h.get("t_mean_surface")), blank(h.get("t_max_surface")), kind, blank(pt),
                                blank(h["t_junction"]), blank(h["margin_k"]), blank(h["p_limit_w"], 6)])
        return out

    def part_points(self):
        """!
        @brief The hottest mesh node under each part (the point read-out of the finite elements), for the parts table.
        @return List, one entry per part of `heater_rows()` in order: degC, or None where the reference model has no point read-out (not the FEM) or the part is on an inner layer.
        """
        ref = self.reference
        if ref.T is None:
            return []
        return [analysis_point_max(ref, h.polygon, h.layer, self.problem.board.outline) for h in self.problem.heaters]

    def write_part_comparison_csv(self, path):
        """!
        @brief Write the parts table to a CSV file: part, layer, power, reading, one column per model (degC) and one difference column per non-reference model (K).
        @param path Output file path.
        @return Number of data rows written (0 when there is nothing to write; the file is then still written with its header).
        """
        cmp = self.part_comparison()
        models = cmp["models"]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["part", "layer", "power_w", "reading"] + [f"{m}_c" for m in models] + [f"{m}_minus_{models[0]}_k" for m in models[1:]])
            rows = self.part_comparison_rows(cmp)
            for r in rows:
                w.writerow([r["part"], r["layer"], round(r["power_w"], 6), r["reading"]]
                           + ["" if r["values"][m] is None else round(r["values"][m], 4) for m in models]
                           + ["" if r["deltas"][m] is None else round(r["deltas"][m], 4) for m in models[1:]])
        return len(rows)

    def summary_columns(self):
        """!
        @brief The columns of the models table that carry a value in this run (the surface column is left out when no model has a surface read-out).
        @return List of SummaryColumn.
        """
        rows = self.table()
        return [c for c in SUMMARY_COLUMNS if c.key != "t_max_surface_c" or any(r["t_max_surface_c"] is not None for r in rows)]

    def summary_grid(self, model_name=None):
        """!
        @brief The models table as strings: the one place that formats it, used by the window, the text report and the Markdown report.
        @param model_name Optional function key -> text for the first column (the window passes the labels of the Simulation panel); the short name of the model (results.MODEL_LABELS) when None, never the key.
        @return tuple (columns, rows, tips): the SummaryColumn list, one list of cell texts per model, and per row a dict {column index: tooltip} (the raw balance).
        """
        cols = self.summary_columns()
        ref = self.reference.model
        rows, tips = [], []
        for r in self.table():
            cells = [c.fmt(r, ref) for c in cols]
            cells[0] = model_name(r["model"]) if model_name is not None else RESULT_MODEL_LABELS.get(r["model"], r["model"])
            rows.append(cells)
            tips.append({i: f"Raw value (out - in) / in = {num(r['energy_balance'], sign=True)}" for i, c in enumerate(cols) if c.key == "energy_balance"})
        return cols, rows, tips

    def to_markdown(self):
        """!
        @brief The comparison table as Markdown, headed by the disclaimer and followed by the warnings.
        @return String.
        """
        ref_label = RESULT_MODEL_LABELS.get(self.reference.model, self.reference.model)
        cols, rows, _ = self.summary_grid()
        lines = [f"> {DISCLAIMER}", "",
                 "| " + " | ".join(c.header_markdown(ref_label) for c in cols) + " |",
                 "| " + " | ".join(":--" if c.left else "--:" for c in cols) + " |"]
        for cells in rows:
            lines.append("| " + " | ".join(cells) + " |")
        lines += self._profile_markdown()
        for w in self.warnings:
            lines.append(f"\n> **Warning**: {w}")
        return "\n".join(lines) + "\n"

    def _profile_markdown(self):
        """!
        @brief Markdown tables of the power-profile decisions and of the time simulation.
        @return List of lines (empty without profiles).
        """
        if not self.decisions:
            return []
        lines = ["", f"Power profiles (decision from the {RESULT_MODEL_LABELS.get(self.profile_reference, self.profile_reference)} step response, "
                     f"threshold {num(self.options.profile.threshold_c)} K):", "",
                 "| Heater | Period [s] | Duty | Average [W] | Peak [W] | Oscillation [K] | % of rise | Decision |",
                 "| :-- | --: | --: | --: | --: | --: | --: | :-- |"]
        for d in self.decisions:
            if d.kind != "constant":
                lines.append(f"| {d.name} | {num(d.period)}{'' if d.repeat else ' (once)'} | {_duty_text(d)} | {d.average_power:.3f} | {d.peak_power:.3f} | "
                             f"{d.oscillation:.2f} | {d.oscillation_percent:.1f} % | {d.regime} |")
            else:
                lines.append(f"| {d.name} | - | - | {d.average_power:.3f} | {d.peak_power:.3f} | - | - | constant |")
        if self.profile_results:
            lines += ["", "| Model | Peak [°C] | Minimum [°C] | Oscillation [K] | Steady, average power [°C] | "
                          "Steady, peak power (bound) [°C] | Windows | Steps | Time [s] |",
                      "| :-- | --: | --: | --: | --: | --: | --: | --: | --: |"]
            for name, r in self.profile_results.items():
                if r.resolved:
                    lines.append(f"| {RESULT_MODEL_LABELS.get(name, name)} | {r.peak:.2f} | {r.minimum:.2f} | {r.oscillation:.2f} | "
                                 f"{r.steady_average_max:.2f} | {r.steady_peak_max:.2f} | {r.windows} | {r.steps} | "
                                 f"{r.seconds:.2f} |")
                else:
                    lines.append(f"| {RESULT_MODEL_LABELS.get(name, name)} | {r.steady_average_max:.2f} (all heaters averaged) | - | - | "
                                 f"{r.steady_average_max:.2f} | {r.steady_peak_max:.2f} | - | - | {r.seconds:.2f} |")
            for name, r in self.profile_results.items():
                for x in r.ripple:
                    lines.append(f"\n> **Ripple ({RESULT_MODEL_LABELS.get(name, name)})**: {x['name']} is held at its average power in the board run and its wave of {num(x['swing_c'], 3)} K peak to peak "
                                 f"({num(x['minus_c'], 3)} to +{num(x['plus_c'], 3)} K about its mean, from the closed-form impedance of the stack) is added at the heater, "
                                 "in the peak and the minimum above and not in the maps.")
        return lines

    def to_text(self, inline_warnings=True, table=True):
        """!
        @brief The comparison table as aligned plain text (two header lines, widths from the longest cell), followed by the warnings.
        @param inline_warnings True: every warning is a `WARNING:` paragraph (the saved report, the command line); False: one closing line says how many there are
                               and that the Warnings list of the window shows them (the on-screen report, which sits under that list).
        @param table False: leave the table out (the window shows it above the report in a table of its own); the warnings part stays.
        @return String.
        """
        lines = []
        if table:
            ref_label = RESULT_MODEL_LABELS.get(self.reference.model, self.reference.model)
            cols, rows, _ = self.summary_grid()
            heads = [c.header_lines(ref_label) for c in cols]
            n_head = max(len(h) for h in heads)
            widths = [max([len(line) for line in h] + [len(row[i]) for row in rows]) for i, h in enumerate(heads)]
            align = lambda text, i: f"{text:<{widths[i]}s}" if cols[i].left else f"{text:>{widths[i]}s}"      # noqa: E731
            for k in range(n_head):                    # A column with a one-line header leaves its second line empty
                lines.append(" ".join(align(h[k] if k < len(h) else "", i) for i, h in enumerate(heads)).rstrip())
            lines.append("-" * (sum(widths) + len(widths) - 1))
            for cells in rows:
                lines.append(" ".join(align(t, i) for i, t in enumerate(cells)))
        if inline_warnings:
            for w in self.warnings:
                lines += ["", f"WARNING: {w}"]                               # A blank line before each warning keeps the list readable (as the Summary tab and the Markdown report)
        elif self.warnings:
            n = len(self.warnings)
            lines += ([""] if lines else []) + [f"({n} warning{'s' if n != 1 else ''}: see the Warnings list above; the saved report keeps {'them' if n != 1 else 'it'}.)"]
        return "\n".join(lines) + "\n"

    def report(self, inline_warnings=True, table=True):
        """!
        @brief Plain-text report with the table, hotspots, zones and heaters (reference model).
        @param inline_warnings True (default, the saved report): the warnings follow the table as `WARNING:` paragraphs; False (the on-screen report): one closing line points to the Warnings list.
        @param table False (the on-screen report): without the models table, which the window shows above the report; the saved report and the command line keep it.
        @return String.
        """
        ref = self.reference
        lines = [f"PCB Thermal Lab {__version__} - report: {self.problem.name}",
                 f"Board {self.problem.board.width * 1000:.1f} × {self.problem.board.height * 1000:.1f} mm, "
                 f"{self.problem.board.layers} layers, ambient {num(self.problem.board.ambient)} °C, "
                 f"total power {self.problem.total_power():.3f} W", "", f"Disclaimer: {DISCLAIMER}", "", self.to_text(inline_warnings, table)]
        if self.h_used:
            b = self.problem.board
            lines.append("")
            lines.append(f"Heat transfer coefficients computed from correlations (emissivity: top {num(b.emissivity_top)}, "
                         f"bottom {num(b.emissivity_bottom)}; {b.orientation} board{' (' + b.natural_form + ' form)' if b.orientation == 'vertical' else ''}, air speed {num(b.air_speed)} m/s, "
                         f"convection multiplier {num(b.h_calibration)}):")
            for name, (ht, hb) in self.h_used.items():
                e = self.results[name].extras
                lines.append(f"  {RESULT_MODEL_LABELS.get(name, name)}: top {ht:.2f} W/m2K (convection {e['h_top_convection']:.2f} + radiation "
                             f"{e['h_top_radiation']:.2f}), bottom {hb:.2f} W/m2K (convection {e['h_bottom_convection']:.2f} + "
                             f"radiation {e['h_bottom_radiation']:.2f}), {int(e['h_iterations'])} iterations")
        if self.decisions:
            lines.append("")
            lines.append(f"Power profiles (steady models use the {self.options.steady_power} power; decision from the "
                         f"{RESULT_MODEL_LABELS.get(self.profile_reference, self.profile_reference)} step response, threshold {num(self.options.profile.threshold_c)} K):")
            for d in self.decisions:
                if d.kind != "constant":
                    lines.append(f"  {d.name}: {'period' if d.repeat else 'one-shot, length'} {num(d.period)} s, duty {_duty_text(d)}, "
                                 f"average {d.average_power:.3f} W, "
                                 f"on {d.peak_power:.3f} W, oscillation {d.oscillation:.2f} K "
                                 f"({d.oscillation_percent:.1f} % of the rise) -> {d.regime}")
                else:
                    lines.append(f"  {d.name}: constant {d.average_power:.3f} W")
            for name, r in self.profile_results.items():
                if r.resolved:
                    lines.append(f"  {RESULT_MODEL_LABELS.get(name, name)}: peak {r.peak:.2f} °C, minimum {r.minimum:.2f} °C, oscillation {r.oscillation:.2f} K "
                                 f"(steady with the average power {r.steady_average_max:.2f} °C, with the peak power "
                                 f"{r.steady_peak_max:.2f} °C); {r.windows} windows, {r.steps} steps, "
                                 f"{'stable' if r.converged else 'not stable'}")
                else:
                    lines.append(f"  {RESULT_MODEL_LABELS.get(name, name)}: every heater averaged; steady {r.steady_average_max:.2f} °C")
                for x in r.ripple:
                    lines.append(f"    {x['name']}: ripple {x['swing_c']:.3f} K peak to peak at the heater ({x['minus_c']:+.3f} to {x['plus_c']:+.3f} K about its mean, closed form of the stack), "
                                 "in the peak and the minimum, not in the maps")
        if "fem" in self.results:
            f = self.results["fem"]
            lines.append(f"FEM read-outs (finite elements, steady state): column mean {f.t_max:.2f} °C (the headline, like for like with the other models), "
                         f"hottest node {f.extras['t_max_point']:.2f} °C" +
                         "".join(f", surface {n} {f.extras[k]:.2f} °C" for n, k in (("top", "t_max_surface_top"), ("bottom", "t_max_surface_bottom")) if k in f.extras) +
                         f"; {int(f.extras['unknowns'])} unknowns, energy balance {num(f.balance_error, sign=True)}")
        if ref.T is not None:
            lines.append(f"Reference model: {RESULT_MODEL_LABELS.get(ref.model, ref.model)}")
            hs = hotspots(ref, self.options.hotspot_c)
            lines.append(f"Hotspots above {num(self.options.hotspot_c)} °C: {len(hs)}")
            for h in hs[:10]:
                # The temperature at the hot-spot point names its read-out (the column mean); the surface maximum and the hottest FEM node of the same hot area follow where the model has them
                also = ""
                if h["t_surface"] is not None:
                    also += f"; surface max {h['t_surface']:.1f} °C ({h['surface_kind']})"
                if h["t_point"] is not None:
                    also += f"; hottest node {h['t_point']:.1f} °C (point)"
                lines.append(f"  layer {h['layer']}: {h['t_max']:.1f} °C (column) at ({h['x_mm']:.1f}, {h['y_mm']:.1f}) mm, "
                             f"{h['area_mm2']:.1f} mm2{also}")
            surf_lines = surface_report_lines(ref)
            if surf_lines:
                lines.append("Read-outs: column (layer mean, used for Tj, margins and comparisons); surface (outer face of the copper; an estimate from the heat fluxes for the FVM, FDM and Analytic, "
                             "computed from the copper slabs or estimated from the links for the 3D solid, resolved by the elements for the FEM)")
                lines += surf_lines
            else:
                lines.append(f"Read-out: column mean (layer mean, used for Tj, margins and comparisons); the {RESULT_MODEL_LABELS.get(ref.model, ref.model)} model has no surface read-out here "
                             "(steady FVM, FDM, Analytic, 3D solid and FEM have one)")
            for h in self.heater_rows():
                extra = f", junction {h['t_junction']:.1f} °C" if h["t_junction"] is not None else ""
                if h["t_ring"] is not None and h["theta"] > 0:
                    extra += f", board ring {h['t_ring']:.1f} °C"
                if h["t_junction_psi"] is not None:
                    extra += f", junction by psi_JB {h['t_junction_psi']:.1f} °C"
                if h["power_top_w"] > 0:
                    extra += f", top path {h['power_top_w']:.2f} W ({100.0 * h['power_top_w'] / h['power_w']:.0f} % of the power, {h['r_top']:.1f} K/W)"
                if h["margin_k"] is not None:
                    extra += f", limit {num(h['tj_max'])} °C (margin {h['margin_k']:.1f} K, power limit {h['p_limit_w']:.2f} W)"
                nominal = f", {h['power_nominal_w']:.2f} W nominal" if abs(h["power_w"] - h["power_nominal_w"]) > 1e-9 else ""
                if "t_max_surface" in h:
                    # Both read-outs exist (always, for the FVM and the FDM): every number names its own
                    kind = thickness.surface_kind(ref, 0 if h["layer"] == 1 else 1)
                    note = kind if (kind != "estimate" or not h["surface_upper"]) else "estimate, upper side"
                    lines.append(f"Heater {h['name']} (layer {h['layer']}, {h['power_w']:.2f} W{nominal}): "
                                 f"column mean {h['t_mean']:.1f}, column max {h['t_max']:.1f} °C{extra}; "
                                 f"surface mean {h['t_mean_surface']:.1f}, surface max {h['t_max_surface']:.1f} °C ({note}; "
                                 f"surface minus column max {signed_fixed(h['t_max_surface'] - h['t_max'], 3)} K)")
                else:
                    lines.append(f"Heater {h['name']} (layer {h['layer']}, {h['power_w']:.2f} W{nominal}): "
                                 f"column mean {h['t_mean']:.1f}, column max {h['t_max']:.1f} °C{extra}")
                    if "surface_bound_k" in h:
                        lines.append("  " + thickness.lumped_surface_note(h["surface_bound_k"], h["layer"]))
            lines += self.part_comparison_lines()
            for z in zone_stats(ref, self.problem):
                surf = (f"; surface mean {z['t_mean_surface']:.1f}, surface max {z['t_max_surface']:.1f} °C ({z['surface_kind']})" if z["t_max_surface"] is not None else "")
                lines.append(f"Zone {z['name']} (layer {z['layer']}): column mean {z['t_mean']:.1f}, "
                             f"column max {z['t_max']:.1f}, column min {z['t_min']:.1f} °C{surf}")
            for k in block_stats(ref, self.problem):
                lines.append(f"Metal block {k['name']} ({k['face']} face): block mean {k['t_mean']:.1f}, block max {k['t_max']:.1f} °C; "
                             f"{k['w_to_block']:.2f} W enter it through the interface, {k['w_to_air']:.2f} W leave by its surface")
        return "\n".join(lines) + "\n"

    def to_dict(self):
        """!
        @brief JSON-ready summary of the whole simulation.
        @return Dict with options, table and per-model summaries.
        """
        d = {"version": __version__, "disclaimer": DISCLAIMER, "problem": self.problem.name, "options": self.options.to_dict(), "reference_model": self.reference.model,
             "table": self.table(), "models": {k: r.summary() for k, r in self.results.items()}}
        if self.decisions:
            d["profile"] = {"reference": self.profile_reference, "error": self.profile_error,
                            "models": {k: r.summary() for k, r in self.profile_results.items()}}
        return d

    def save(self, directory, plots=True, view=None, cmap="inferno", surface_files=False):
        """!
        @brief Write summary.json, report.txt, one CSV per field, the tables of the reference model (hotspots, zones, parts: `write_statistics_csv`) and, optionally, the figures.
        @param directory Output directory (created if needed).
        @param plots If True, also write PNG figures (needs matplotlib).
        @param view Optional plots.MapView for the temperature maps (View, underlay such as the copper or the image, opacity: what the Display panel of the window says); None draws them as always.
        @param cmap Colour map name of the temperature maps.
        @param surface_files False (default): no surface files (the report and summary.json always carry the surface numbers); True: also surface_<model>.csv (and, with plots,
               surface_<model>_top.png and _bottom.png) for every model that holds the surface read-out (the first seven columns are the format of earlier versions, then model,
               surface_kind and T_point_c are appended). On request only: the field_<model>.csv and fields_<model>.png stay the column.
        @return List of written file paths.
        """
        os.makedirs(directory, exist_ok=True)
        written = []

        def path(name):
            p = os.path.join(directory, name)
            written.append(p)
            return p

        with open(path("summary.json"), "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
        with open(path("report.txt"), "w", encoding="utf-8") as fh:
            fh.write(self.report())
        for name, r in self.results.items():
            if r.T is None:
                continue
            # Sample positions of the field: cell centres for a cell field, the grid points (from 0) for a node field (the FDM); SteadyResult.coords() holds the rule
            # (before 2.9.0 every model was written at cell centres, half a cell off for the FDM)
            xs, ys = r.coords()
            with open(path(f"field_{name}.csv"), "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["layer", "x_mm", "y_mm", "T_c"])
                for l in range(r.T.shape[0]):
                    for i in range(r.T.shape[1]):
                        for j in range(r.T.shape[2]):
                            w.writerow([l + 1, round(float(xs[j]) * 1000, 4),
                                        round(float(ys[i]) * 1000, 4), round(float(r.T[l, i, j]), 4)])
        # The tables of the Components page, beside the fields: new files, every temperature under its read-out name
        self.write_statistics_csv(path)
        if surface_files:
            for name, r in self.results.items():
                if r.T is None or "T_surface" not in r.arrays:
                    continue
                with open(path(f"surface_{name}.csv"), "w", newline="") as fh:
                    w = csv.writer(fh)
                    # The first seven columns are the format of every earlier version (never reordered or renamed); the last three are appended: the model, how the surface was
                    # obtained (estimate, computed, resolved) and the hottest mesh node of the cell (the FEM only, blank for the others)
                    w.writerow(["face", "x_mm", "y_mm", "T_surface_c", "T_surface_mean_c", "T_column_c", "upper_estimate", "model", "surface_kind", "T_point_c"])
                    # Positions as in field_<model>.csv: cell centres for a cell field, the grid points for a node field (the FDM), from SteadyResult.coords()
                    xs, ys = r.coords()
                    for face, tag, layer in ((0, "top", 0), (1, "bottom", r.T.shape[0] - 1)):
                        kind = thickness.surface_kind(r, face)
                        for i in range(r.T.shape[1]):
                            for j in range(r.T.shape[2]):
                                if np.isfinite(r.arrays["T_surface"][face, i, j]):
                                    point = ""
                                    if "T_point" in r.arrays and np.isfinite(r.arrays["T_point"][face, i, j]):
                                        point = round(float(r.arrays["T_point"][face, i, j]), 4)
                                    w.writerow([tag, round(float(xs[j]) * 1000, 4), round(float(ys[i]) * 1000, 4), round(float(r.arrays["T_surface"][face, i, j]), 4),
                                                round(float(r.arrays["T_surface_mean"][face, i, j]), 4), round(float(r.T[layer, i, j]), 4), int(r.arrays["T_surface_flag"][face, i, j]),
                                                name, kind, point])
        for name, r in self.profile_results.items():
            if not r.resolved:
                continue
            with open(path(f"profile_{name}.csv"), "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["t_s", "Tmax_c"] + [f"T_{d.name}_c" for d in self.decisions])
                for k in range(len(r.times)):
                    w.writerow([round(float(r.times[k]), 6), round(float(r.t_max[k]), 4)] +
                               [round(float(r.t_heaters[j, k]), 4) for j in range(len(self.decisions))])
        if len(self.part_models()) > 1 and self.problem.heaters:
            self.write_part_comparison_csv(path("parts_by_model.csv"))
        if plots:
            from . import plots
            for name, r in self.profile_results.items():
                if r.resolved:
                    plots.plot_profile_series(r, self.problem, path(f"profile_{name}.png"))
                    plots.plot_peak_map(r, self.problem, path(f"peak_map_{name}.png"))
            for name, r in self.results.items():
                if r.T is not None:
                    plots.plot_fields(r, self.problem, path(f"fields_{name}.png"), view=view, cmap=cmap)
            if surface_files:
                for name, r in self.results.items():
                    if r.T is not None and "T_surface" in r.arrays:
                        for face, tag in ((0, "top"), (1, "bottom")):
                            if np.isfinite(r.arrays["T_surface"][face]).any():
                                plots.plot_surface(r, self.problem, path(f"surface_{name}_{tag}.png"), face, cmap=cmap)
            if len(self.results) > 1:
                plots.plot_comparison(self.results, path("comparison.png"), self.reference.model)
            plots.plot_profiles(self.results, self.problem, path("profiles.png"))
        return written


def suggest_cell_mm(problem, lo=0.25, hi=2.0, models=None, fraction=None, transient=False, base=memory.BASE_DEFAULT, laminate_params=None, fem_params=None):
    """!
    @brief Cell size that resolves the smallest heater with about four cells across its narrow side, and that the memory guard accepts.
    @details When models are given, a cell that the guard would refuse for one of them (fvm, fdm, solid3d) is replaced by the smallest cell that fits (memory.cell_that_fits),
             which may be above hi: the memory wins over the resolution, and the caller says so (for a board with imported copper `copper.auto_cell_note(problem, cell)` is
             the sentence). A board with imported copper (mapping other than 'fill') is capped at copper.COARSE_CELL_MM (1 mm) before the memory is considered. Only the model keys are checked ("all" or "compare" must be
             expanded by the caller).
    @param problem A Problem.
    @param lo Smallest cell size returned from the heaters (mm).
    @param hi Largest cell size returned from the heaters (mm); also the answer when there is no heater.
    @param models Model keys the cell has to fit (None: the memory is not considered).
    @param fraction Share of the physical memory allowed (None: memory.default_fraction()).
    @param transient True when the cell is for a time simulation (memory.TRANSIENT_FACTOR).
    @param base Resident bytes of the process that will solve: memory.BASE_DEFAULT for the calculation process of the window (default), None for this process
                (the command line solves in its own process).
    @param laminate_params Tuple (s_max in m, n_max) of the laminate rule that the run will use (None: the current values), because they change the unknowns the guard counts.
    @param fem_params Tuple (elements across a gap, refinement) of the FEM mesh that the run will use (None: the defaults), because they change the unknowns the guard counts for the FEM.
    @return Cell size in millimetres: the heater-based one clipped to [lo, hi], enlarged until the models fit.
    """
    sizes = [min(np.ptp(h.polygon[:, 0]), np.ptp(h.polygon[:, 1])) * 1000.0 for h in problem.heaters if h.power > 0]
    cell = float(min(max(min(sizes) / 4.0, lo), hi)) if sizes else hi
    # Imported copper wants a cell of 1 mm or less (the faces read 7 to 10 % too hot at 2 mm): Auto stays there unless the memory forces more
    cell = copper.auto_cell_cap(problem, cell)
    if models:
        for v in memory.check(problem, tuple(models), cell, fraction=fraction, transient=transient, base=base, refuse="return", quiet=True, laminate_params=laminate_params,
                                fem_params=fem_params):
            if v.verdict == "refuse" and v.cell_fit:
                cell = max(cell, v.cell_fit)
    return cell


def _top_path_split(problem, pr, totals, once, active):
    """!
    @brief Find the heat that enters the board from every part with a top path, for given total powers of the parts.
    @details The unknown of part i is P_b,i, the heat into the board. The part sends p_top,i = part_split(T_max,i(P_b)) to the ambient through its top, so the
             split is the root of g_i(P_b) = P_b,i - P_i + p_top,i = 0. A plain fixed-point iteration P_b <- P - p_top(T_max(P_b)) has the slope
             -R_b/(R_top + theta) (R_b: the board's resistance under the part) and diverges when it exceeds 1, which happens on small pads, so it is not used.
             g is monotone in P_b (g' = 1 + R_b/(R_top + theta) >= 1, 1 where part_split clips the top heat at P) with g(0) <= 0 <= g(P): the root is bracketed by [0, P].
             One part: Illinois regula falsi on [0, P]; with fixed face coefficients the board is affine in P_b, so the secant between the two ends gives
             the root at once (3 board solves in all) unless the top heat is clipped at P_b = P (R_b > R_top, the small pads: g has a kink, 6 solves);
             with computed coefficients (Picard loop inside every solve) it takes 6 to 7, and up to about 20 when the root is close to the clip.
             Several parts: their splits interact through the board; a Broyden quasi-Newton iteration on the vector P_b (starting Jacobian by finite
             differences with the wide steps P_b,j -> 0, exact for an affine board only when no top heat is clipped and the hottest cells do not move), projected
             on [0, P] and with step halving, solves the coupled system (measured on random boards of 2 to 4 parts: median 8 to 9 solves, 90 % within 25, at most 57).
    @param problem The Problem (not modified; owns the heaters and their top paths).
    @param pr Working copy of the problem whose heater powers are set here to the board powers.
    @param totals Power dissipated by every part in W (fixed during this solve).
    @param once Function pr -> (SteadyResult, (h_top, h_bottom) or None) that solves the board.
    @param active Indices of the parts with a top path and a junction (the others send all their power into the board).
    @return Tuple (SteadyResult, hh, board powers in W, number of board solves, converged flag).
    """
    count = [0]

    def evaluate(x):
        # One board solve with the board powers x of the active parts; returns the residuals g_i and the solution
        board = list(totals)
        for k, xi in zip(active, x):
            board[k] = float(xi)
        for h, pw in zip(pr.heaters, board):
            h.power = pw
        res, hh = once(pr)
        count[0] += 1
        rows = heater_stats(res, problem, totals)
        g = np.array([board[k] - totals[k] + part_split(problem.heaters[k], rows[k]["t_max"], totals[k], res.ambient)[1] for k in active])
        return g, res, hh, board

    scale = np.array([totals[k] for k in active])
    tol = 1e-5                                               # Relative to the part's power: far below the 0.1 K that matters
    best = None                                              # (worst relative residual, res, hh, board)

    def keep(g, res, hh, board):
        nonlocal best
        err = float(np.max(np.abs(g) / scale))
        if best is None or err < best[0]:
            best = (err, res, hh, board)
        return err

    if len(active) == 1:
        p = scale[0]
        g_hi, res, hh, board = evaluate(np.array([p]))       # All the power into the board: the first iterate of the old loop, g >= 0
        if keep(g_hi, res, hh, board) > tol:
            g_lo, res, hh, board = evaluate(np.array([0.0]))                # Nothing into the board: g <= 0
            if keep(g_lo, res, hh, board) > tol:
                glo, ghi, g_lo_v, g_hi_v, side = 0.0, p, float(g_lo[0]), float(g_hi[0]), 0
                for _ in range(40):
                    x = ghi - g_hi_v * (ghi - glo) / (g_hi_v - g_lo_v)      # Secant (regula falsi) between the ends of the bracket
                    g, res, hh, board = evaluate(np.array([x]))
                    if keep(g, res, hh, board) <= tol or ghi - glo < 1e-9 * p:
                        break
                    gv = float(g[0])
                    if gv > 0:                                               # Root below x: the upper end moves
                        ghi, g_hi_v = x, gv
                        if side == 1:
                            g_lo_v *= 0.5                                    # Illinois: halve the retained end so the bracket keeps shrinking
                        side = 1
                    else:
                        glo, g_lo_v = x, gv
                        if side == -1:
                            g_hi_v *= 0.5
                        side = -1
    else:
        n = len(active)
        x = scale.copy()
        g0, res, hh, board = evaluate(x)
        keep(g0, res, hh, board)
        if best[0] > tol:
            jac = np.empty((n, n))
            for j in range(n):
                xj = x.copy()
                xj[j] = 0.0
                gj, res, hh, board = evaluate(xj)
                keep(gj, res, hh, board)
                jac[:, j] = (g0 - gj) / scale[j]                        # dg/dP_b,j over the whole range
            g = g0
            for _ in range(40):
                try:
                    step = np.linalg.solve(jac, -g)
                except np.linalg.LinAlgError:
                    break
                lam = 1.0
                for _ in range(6):                                       # Halve the step until the projected trial does not make the residual worse
                    xn = np.clip(x + lam * step, 0.0, scale)
                    gn, res, hh, board = evaluate(xn)
                    err = keep(gn, res, hh, board)
                    if np.max(np.abs(gn) / scale) <= np.max(np.abs(g) / scale) or lam < 0.1:
                        break
                    lam *= 0.5
                if err <= tol:
                    break
                dx, dg = xn - x, gn - g
                if float(dx @ dx) > 0:
                    jac = jac + np.outer(dg - jac @ dx, dx) / float(dx @ dx)  # Broyden "good" update
                x, g = xn, gn
    err, res, hh, board = best
    # The best iterate is returned (for a converged run it is the last one); the board powers pair with it
    return res, hh, board, count[0], err <= 10 * tol


def _solve_with_tc(problem, name, options, computed):
    """!
    @brief Solve one model, iterating on the powers when a heater has a power temperature coefficient or a top path.
    @details P = P0 (1 + tc (Tj - 25 °C)) with Tj the junction (or the hottest board point under a part without theta); with a top path (theta_sa) the part sends
             part of P to the ambient through the top and only the rest enters the board (analysis.part_split).
             The power coefficient is a fixed-point loop around the solve, like the computed heat transfer coefficients: it stops when the powers change by less than
             1e-5 (relative), or reports a thermal runaway when the device passes 1500 °C or the power grows 50 times (no stable operating point; the slope of the loop
             alpha P0 R is the physical runaway condition); after 80 iterations without either it warns that the powers did not settle.
             The split of a part with a top path is not a fixed-point loop: for the powers of the parts it is the root of a monotone scalar equation per part, solved
             by _top_path_split (secant / quasi-Newton), because the fixed-point iteration diverges when the board under the part resists more than the top path.
             With both, the power coefficient loop goes around the top-path solve. Without either it is a plain solve.
    @param problem A Problem (steady powers; it is not modified).
    @param name Model name.
    @param options SolverOptions.
    @param computed True when the board uses computed heat transfer coefficients.
    @return Tuple (SteadyResult, (h_top, h_bottom) or None, list of total powers dissipated by the parts or None).
    """
    def once(pr):
        if computed:
            res, ht, hb, _ = _solve_computed_h(pr, name, options)
            return res, (ht, hb)
        return _run_model(pr, name, options), None

    tcs = [h.power_tc for h in problem.heaters]
    tops = [h.top_resistance() > 0 for h in problem.heaters]
    if not any(tcs) and not any(tops):
        res, hh = once(problem)
        return res, hh, None
    base = [h.power for h in problem.heaters]
    pr = copy.deepcopy(problem)
    totals = list(base)                      # Power dissipated by every part
    runaway, settled, split_ok, solves = False, False, True, 0
    change = 0.0
    # The parts are solved again and again with other powers (top-path split, power coefficient): with fixed face coefficients the board matrix repeats,
    # and its LU is reused within this block (FVM and FDM direct solve; fvm.factor_reuse)
    with fvm.factor_reuse():
        for it in range(1, 81):
            # Parts whose top heat must be solved for: a top path, a junction to hang it on, and some power
            active = [k for k, h in enumerate(problem.heaters) if tops[k] and h.junction_theta() > 0 and totals[k] > 0]
            if active:
                res, hh, board, n, ok = _top_path_split(problem, pr, totals, once, active)
                solves += n
                split_ok = split_ok and ok
            else:
                for h, pw in zip(pr.heaters, totals):
                    h.power = pw
                res, hh = once(pr)
                solves += 1
            new_total = []
            for h, row, b, tc in zip(problem.heaters, heater_stats(res, problem, totals), base, tcs):
                device = row["t_junction"] if row["t_junction"] is not None else row["t_max"]
                total = max(b * (1.0 + tc * (device - 25.0)), 0.0) if tc else b
                new_total.append(total)
                runaway = runaway or device > 1500.0 or (b > 0 and total > 50.0 * b)
            change = max((abs(a - c) / max(c, 1e-9) for a, c in zip(new_total, totals)), default=0.0)
            if runaway or change < 1e-5:
                settled = not runaway
                break                                                   # `totals` still pairs with the board power of the last solve
            totals = new_total
    res.extras["power_tc_iterations"] = float(it)
    res.extras["top_path_solves"] = float(solves)
    res.extras["thermal_runaway"] = float(runaway)
    if runaway:
        res.warnings.append(warn("no stable operating point: the power grows faster with temperature than the board removes heat (thermal runaway)", ALERT))
    elif not settled:
        # Close to runaway the fixed point converges slowly; the result is the last iterate, not the operating point
        res.warnings.append(warn(f"the powers of the parts did not settle in {it} iterations (last relative change {num(change)}): "
                                 "the board is close to thermal runaway and the temperatures are underestimated", ALERT))
    if not split_ok:
        res.warnings.append(warn("the top-path split did not converge: the heat taken by the top of a part and the heat entering the board are not consistent "
                                 "(the junction temperatures may be wrong)", ALERT))
    return res, hh, totals


def _block_flux_result(sim):
    """!
    @brief The result that carries the heat flux into the metal blocks, for the thick-plate warning.
    @details The reference result of the FVM or FDM has it. For the other models (LPTN, Analytic, 3D solid) a quiet auxiliary FVM run of the same
             problem (steady power, cell of at least 2 mm, no other model, its own warnings dropped) gives it, so the warning rests on a simulation and
             not on the flux of the footprint, which overstates a block under the board 5 to 70 times. Nothing is run without a metal block.
    @param sim Simulation with its results.
    @return SteadyResult with arrays["block_flux"], or the reference result when no such run is possible (the check then falls back to the footprint flux).
    """
    ref = sim.reference
    if "block_flux" in ref.arrays or not blocks.has_blocks(sim.problem):
        return ref
    try:
        steady = sim.problem.steady_copy(sim.options.steady_power) if sim.problem.has_profiles() else sim.problem
        aux = simulate(steady, SolverOptions(models=("fvm",), cell_mm=max(sim.options.cell_mm, 2.0), laminate_s_max_mm=sim.options.laminate_s_max_mm,
                                           laminate_n_max=sim.options.laminate_n_max))
    except ValueError:
        return ref
    return aux.reference


# Note of the Results summary when the heat transfer coefficients are computed (once per run)
CONVECTION_NOT_MEASURED_NOTE = ("the computed heat transfer coefficients are published correlations of a plate in open air and have not been compared "
                                "with a measured copper board (the conduction is checked against independent solvers); treat the absolute temperature "
                                "as uncertain by the uncertainty of h, or fit the convection multiplier to a measurement")


def _part_warnings(sim):
    """!
    @brief Warnings after the solves, once per simulation: junction above its limit, a theta that is probably not a junction-to-pad value, unused coefficients,
           the plate, channel and LPTN-zone checks and the low face Rayleigh number of a vertical board (checks.check_low_rayleigh).
    @param sim Simulation with its results.
    @return List of strings.
    """
    out = []
    runaway = any(r.extras.get("thermal_runaway") for r in sim.results.values())
    for row, h in zip(sim.heater_rows(), sim.problem.heaters):
        if row["margin_k"] is not None and row["margin_k"] < 0 and not runaway:
            out.append(warn(f"{row['name']}: the junction reaches {row['t_junction'] if row['t_junction'] is not None else row['t_max']:.1f} °C, "
                            f"{-row['margin_k']:.1f} K above its limit of {num(row['tj_max'])} °C (power limit {row['p_limit_w']:.2f} W with this board)", ALERT))
        if h.is_component() and h.theta > 0 and row["power_board_w"] * h.theta > max(row["t_max"] - sim.reference.ambient, 0.0) > 0:
            out.append(f"{row['name']}: theta x P = {row['power_board_w'] * h.theta:.1f} K is larger than the board's own rise under the part "
                       f"({row['t_max'] - sim.reference.ambient:.1f} K): check that theta is a junction-to-pad number (theta_JC(bot), theta_J-L) and not theta_JA")
    out += check_lumped_zones(sim.problem, sim.results.get("lumped"))
    flux_result = _block_flux_result(sim)
    # With computed coefficients the film term of the bound uses those of the reference solve (its last Picard step), not the typed starting guess
    ex = sim.reference.extras
    h_faces = (ex["h_top"], ex["h_bottom"]) if sim.problem.board.h_mode == "computed" and "h_top" in ex and "h_bottom" in ex else None
    out += check_thick_plates(sim.problem, sim.heater_rows(), flux_result, h_faces, model=sim.reference.model)
    # The block temperature of the reference model itself when it has one (FVM, FDM, 3D solid); the auxiliary FVM only for the LPTN and Analytic
    out += check_fin_channels(sim.problem, sim.reference if "block_T" in sim.reference.arrays else flux_result)
    if sim.problem.board.h_mode == "computed":
        # Once per simulation, from the face means of the reference model (the coefficients of its last Picard step, within 0.01 W/m2K), so that the
        # five models do not repeat it; the bottom face of a one-layer board is its last laminate node, as in _solve_computed_h
        ref = sim.reference
        info = convection.board_h(sim.problem.board, ref.layer_mean[0], ref.extras.get("bottom_face_mean", ref.layer_mean[-1]))[2]
        out += check_low_rayleigh(sim.problem.board, info)
        # One short, calm line per run: the correlations are not checked against a measured copper board (docs/theory.md 8)
        out.append(CONVECTION_NOT_MEASURED_NOTE)
    if sim.problem.has_profiles() and any(h.power_tc for h in sim.problem.heaters):
        out.append("the power temperature coefficient is applied to the steady-state models only, not to the time simulation")
    if sim.problem.has_profiles() and any(h.top_resistance() > 0 for h in sim.problem.heaters):
        out.append("the top path (heatsink on the package) is applied to the steady-state models only: the time simulation sends all the power into the board")
    return out


def _run_model(problem, name, o):
    """!
    @brief Run one model with the matching options.
    @param problem The Problem.
    @param name Model name.
    @param o SolverOptions.
    @return SteadyResult.
    """
    if name in RECTANGLE_ONLY and problem.board.has_outline():
        # Solve the rectangle of the same area, then stretch the field back over the real box (the cells outside the outline are blanked by the plots)
        eq, s = problem.equivalent_rectangle()
        res = _run_model(eq, name, o)
        res.dx, res.dy = res.dx / s, res.dy / s
        res.equivalent_scale = s                           # The plots can draw the field as solved (plots.draw_field) and the gradient uses the solved spacing
        if res.t_max_location is not None:
            layer, x, y = res.t_max_location
            res.t_max_location = (layer, x / s, y / s)
        res.warnings.append(f"the board has an outline: computed on a rectangle of the same area (box and positions scaled by {s:.3f}) and stretched back onto the real box; "
                            "the application can show that rectangle as solved (Equiv. rect. above the map); "
                            "expect a few percent of difference, more for parts near the edge or in a narrow arm; the FVM, FDM and 3D solid use the real shape")
        return res
    if name == "fvm":
        return fvm.solve_steady(problem, cell_mm=o.cell_mm, method=o.linear_solver, memory_limit=memory.limit_bytes(o.memory_fraction))
    if name == "fdm":
        return fdm.solve_steady(problem, cell_mm=o.cell_mm)
    if name == "solid3d":
        return solid3d.solve_steady(problem, cell_mm=o.cell_mm, memory_fraction=o.memory_fraction)
    if name == "fem":
        return fem.solve_steady(problem, cell_mm=o.cell_mm, memory_fraction=o.memory_fraction, gap_elements=o.fem_gap_elements, refine=float(o.fem_refine))
    if name == "lumped":
        return lumped.solve_steady(problem, rings=o.lumped_rings, cell_mm=lumped.cell_for(problem, o.cell_mm))
    return analytic.solve_steady(problem, cell_mm=min(max(o.cell_mm, 0.5), 1.0), n_terms=o.analytic_modes,
                                 local_corrections=o.analytic_local_corrections)


def _duty_text(d):
    """!
    @brief Duty of a decision as text: a percentage for a square wave, a dash for a table.
    @param d HeaterDecision.
    @return String.
    """
    return "-" if d.duty != d.duty else f"{d.duty:.0%}"       # NaN is the only value that differs from itself


def _solve_computed_h(problem, name, o):
    """!
    @brief Steady solution with the face coefficients computed from the correlations (Picard iteration).
    @details h_top and h_bottom depend on the mean face temperature, which depends on h: the model is solved, the
             coefficients are recomputed from the mean temperature of the top and bottom layers, and the loop repeats until
             they change by less than 0.01 W/m2K (typically 3 to 6 solves). The edge coefficient stays as typed.
    @param problem A Problem whose board has h_mode "computed".
    @param name Model name.
    @param o SolverOptions.
    @return Tuple (SteadyResult, h_top, h_bottom, iterations).
    """
    p = copy.deepcopy(problem)
    b = p.board
    ht, hb = b.h_top, b.h_bottom                    # The typed values are the starting guess
    res, it = None, 0
    for it in range(1, 31):
        b.h_top, b.h_bottom = ht, hb
        res = _run_model(p, name, o)
        # The bottom face of a one-layer board is its last laminate node (laminate.py), not the copper node
        nt, nb, info = convection.board_h(problem.board, res.layer_mean[0], res.extras.get("bottom_face_mean", res.layer_mean[-1]))
        done = abs(nt - ht) < 0.01 and abs(nb - hb) < 0.01
        ht, hb = nt, nb
        if done:
            break
    # Report the coefficients that produced the result (the last solve used the previous pair, within 0.01)
    res.extras.update({"h_top": ht, "h_bottom": hb, "h_iterations": float(it),
                       "h_top_convection": info["top"]["convection"], "h_top_radiation": info["top"]["radiation"],
                       "h_bottom_convection": info["bottom"]["convection"], "h_bottom_radiation": info["bottom"]["radiation"]})
    if problem.board.orientation == "horizontal" and not 1e2 <= info["top"]["rayleigh"] <= 1e7:
        # The face-up law (0.54 Ra^(1/4), Lloyd and Moran) is compared with the Raithby-Hollands form printed by Lienhard: they agree within about 15 to 22 % from 1e2 to 1e7
        # (the program is lower below about 2e3, higher above); typical boards have a top-face Ra of 1e2 to 1e5, so the old band 1e4 to 1e11 warned where the law reads hot
        res.warnings.append(f"the top-face Rayleigh number {num(info['top']['rayleigh'], 2)} is outside 100.00 to 10.00E6, "
                            "the range where the face-up law and the law printed by Lienhard (Raithby-Hollands) agree within about 15 to 22 %; "
                            "the face-up coefficient is uncertain by more than that")
    # The two faces differ only by the film temperature; the one farthest from the laminar range is quoted
    res_out = [r for r in (info["top"].get("reynolds", 0.0), info["bottom"].get("reynolds", 0.0)) if not 1e2 <= r <= 1e5]
    if problem.board.air_speed > 0.0 and res_out:
        re_max = max(res_out, key=lambda r: abs(math.log10(max(r, 1e-9) / 1e3)))
        # Laminar flat-plate law (Lienhard p 309; Yovanovich and Teertstra eq. 12): below about 100 the conduction term it omits raises h, above about 1e5 a board with parts is
        # likely turbulent; both make the result hot, so this is a note on the safe side
        res.warnings.append(f"the Reynolds number {num(re_max, 2)} of the forced air is outside 100.00 to 100.00E3, the laminar flat-plate range of the forced-air law: "
                            "the coefficient is on the low side and the result is on the hot side")
    if problem.board.orientation == "horizontal" and not 1e2 <= info["bottom"]["rayleigh"] <= 1e9:
        # The face turned down uses a 1/5 law whose sources cover 40 to 8e3 (numerical strip), 10 to 1.25e8 (scattered experiments) and 1.25e5 to 1.25e8 on A/P
        # (Fujii-Imura); the 1e4 to 1e9 of Incropera's 0.52 is recalled, not confirmed. Boards sit at 1e2 to 5e6: a small board at a few kelvin falls below
        res.warnings.append(f"the bottom-face Rayleigh number {num(info['bottom']['rayleigh'], 2)} is outside 100.00 to 1.00E9, "
                            "where the law of that face has published support (the 1/5 law of a face turned down; a board colder than the air uses the face-up law there); "
                            "the coefficient is an extrapolation")
    if problem.board.orientation == "vertical" and problem.board.natural_form == "laminar" and info["top"]["rayleigh"] > 1e9:
        # The laminar form of Churchill and Chu is meant for Ra below 1e9 (a board of about 0.5 m or more); the general form covers the whole range
        res.warnings.append(f"the Rayleigh number {num(info['top']['rayleigh'], 2)} is above 1.00E9, outside the laminar form of the vertical-plate correlation: "
                            "choose the general form")
    if it == 30 and not done:
        res.warnings.append(warn("the computed heat transfer coefficients did not settle in 30 iterations", ALERT))
    return res, ht, hb, it


def calibrate_convection(problem, measured_c, options=None, model="fvm", heater=None):
    """!
    @brief Fit the convection multiplier (Board.h_calibration) so that the model reproduces a measured temperature.
    @details The board is put in computed mode and the multiplier is found by bisection on its logarithm (the temperature falls
             as the multiplier grows). The measured quantity is the hottest point of the board, or the hottest point under a
             named heater. The correlations are for isothermal plates; the published plate results differ by about +-20 % (vertical) and +-50 % (horizontal, face up) (audit L1L5 finding 3);
             this turns one measurement into the correction. Use a measurement taken in steady state, with the same power,
             and note that the multiplier absorbs every other model error (copper, vias, enclosure) at that operating point.
    @param problem A Problem (it is not modified).
    @param measured_c Measured steady temperature in °C.
    @param options SolverOptions (default: 1 mm cell); only the chosen model is run.
    @param model "fvm" (default), "lumped" or "analytic".
    @param heater Name of the heater whose footprint maximum was measured; None for the board maximum.
    @return Tuple (multiplier, model temperature with it in °C).
    @throws ValueError If the measured value is not between the temperatures with multipliers 0.1 and 10.
    """
    options = copy.deepcopy(options) if options else SolverOptions()
    options.models = (model,)
    with laminate.using(*options.laminate_params()):                  # The board of the project: its laminate rule, as in simulate()
        return _calibrate_convection(problem, measured_c, options, heater)


def _calibrate_convection(problem, measured_c, options, heater):
    """!
    @brief Body of calibrate_convection(), run with the laminate numbers of the options in force.
    @param problem A Problem (it is not modified).
    @param measured_c Measured steady temperature in °C.
    @param options SolverOptions (a private copy) with the one model to run in models.
    @param heater Name of the heater whose footprint maximum was measured; None for the board maximum.
    @return Tuple (multiplier, model temperature with it in °C).
    @throws ValueError If the measured value is not between the temperatures with multipliers 0.1 and 10.
    """
    from .analysis import heater_stats
    model = options.models[0]
    p = copy.deepcopy(problem)
    p.board.h_mode = "computed"
    steady = p.steady_copy(options.steady_power) if p.has_profiles() else p

    def predicted(multiplier):
        steady.board.h_calibration = multiplier
        res = _solve_computed_h(steady, model, options)[0]
        if heater is None:
            return res.t_max
        rows = [r for r in heater_stats(res, steady) if r["name"] == heater]
        if not rows:
            raise ValueError(f"no heater named '{heater}'")
        return rows[0]["t_max"]

    lo, hi = math.log(0.1), math.log(10.0)
    if not predicted(math.exp(hi)) <= measured_c <= predicted(math.exp(lo)):
        raise ValueError(f"the measured {num(measured_c)} °C is outside what a multiplier between 0.1 and 10 can give "
                         f"({predicted(math.exp(hi)):.1f} to {predicted(math.exp(lo)):.1f} °C): check the powers, the ambient "
                         "temperature and where the measurement was taken")
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if predicted(math.exp(mid)) > measured_c:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-3:
            break
    m = math.exp(0.5 * (lo + hi))
    return m, predicted(m)


def step_response(problem, model, options):
    """!
    @brief Unit-step responses of the heaters with one model (the input of the average-or-resolve decision).
    @param problem A Problem with at least one heater.
    @param model "fvm", "fdm", "fem", "lumped" or "analytic".
    @param options SolverOptions.
    @return profiles.StepResponse.
    @throws ValueError For a model with no step response.
    """
    with laminate.using(*options.laminate_params()):
        return _step_response(problem, model, options)


# The step response of the decision is computed at a cell of at least this size, as before, unless a part with a profile is smaller than a few cells (response_cell_mm)
RESPONSE_CELL_MM = 2.0

# Finest cell of the step response of a small part (mm); the same floor as Auto (suggest_cell_mm)
RESPONSE_CELL_FLOOR_MM = 0.25


def response_cell_mm(problem, model, options):
    """!
    @brief Cell of the step response behind the average-or-resolve decision, finer for a small part.
    @details The response used to be computed at ``max(cell, 2 mm)`` whatever the parts: a 2 mm part is one cell and its swing is already 0.67 of the truth at 0.1 Hz (0.37 to 0.51
             at 1 Hz), so a small part was averaged although its wave exceeded the budget (research/fast-wave-oscillation 8.3). The cell is now at most a quarter of the narrow side of
             the smallest part with a profile (about four cells across), not finer than RESPONSE_CELL_FLOOR_MM, not coarser than the old one, and enlarged by a quarter at a time until the
             memory guard says "ok" for a transient of the model (the response needs one factorisation per stage, like an animation).
    @note The cost is that of a finer transient: on a 100 x 80 mm board with a 2 mm part (cell 0.5 mm) the response took 5.9 s and 0.33 GB on two layers and 22 s and 1.1 GB on
          four, against 0.1 and 0.5 s at 2 mm (docs/validation.md 37.3); a 0.5 mm part on the four-layer board asks for 0.25 mm, which the memory guard estimates at 6.9 GB and
          accepts ("ok" below 60 % of 16 GB). With copper under the part the closed-form floor already covers the fast waves, so the finer cell matters for slow waves and for
          bare laminate.
    @see docs/theory.md 10.5 item 4, research/fast-wave-oscillation INTEGRATION.md D.
    @param problem A Problem.
    @param model "fvm" or "fdm".
    @param options SolverOptions (cell, memory fraction, laminate numbers).
    @return Cell size in millimetres.
    """
    base = max(options.cell_mm, RESPONSE_CELL_MM)
    sizes = [min(np.ptp(h.polygon[:, 0]), np.ptp(h.polygon[:, 1])) * 1000.0 for h in problem.heaters if h.profile is not None]
    if not sizes:
        return base
    cell = min(base, max(min(sizes) / 4.0, RESPONSE_CELL_FLOOR_MM))
    while cell < base:
        verdicts = memory.check(problem, (model,), cell, fraction=options.memory_fraction, transient=True, base=memory.BASE_DEFAULT, refuse="return", quiet=True,
                                laminate_params=options.laminate_params())
        if all(v.verdict == "ok" for v in verdicts):
            break
        cell = min(cell * 1.25, base)                              # The memory wins over the resolution: coarser until it fits, never beyond the old cell
    return cell


def _step_response(problem, model, options):
    """!
    @brief Body of step_response(), run with the laminate numbers of the options in force.
    @param problem A Problem with at least one heater.
    @param model "fvm", "fdm", "fem", "lumped" or "analytic".
    @param options SolverOptions.
    @return profiles.StepResponse.
    @throws ValueError For a model that has no step response (the 3D solid, an unknown key): it used to be answered by the Analytic without a word.
    """
    if model in ("fvm", "fdm"):
        cell = response_cell_mm(problem, model, options)
        return (profiles.step_response_fvm if model == "fvm" else profiles.step_response_fdm)(problem, cell_mm=cell)
    if model == "fem":
        cell = response_cell_mm(problem, model, options)
        return profiles.step_response_fem(problem, cell_mm=cell, gap_elements=options.fem_gap_elements, refine=float(options.fem_refine), memory_fraction=options.memory_fraction)
    if model == "lumped":
        t, z, r = lumped.step_responses(problem, rings=options.lumped_rings, cell_mm=lumped.cell_for(problem, options.cell_mm))
    elif model == "analytic":
        t, z, r = analytic.step_responses(problem, cell_mm=min(max(options.cell_mm, 0.5), 1.0), n_terms=options.analytic_modes)
    else:
        raise ValueError(f"no step response for the model {model!r}")
    return profiles.StepResponse(model, t, z, r)


def _run_profiles(sim, progress, start):
    """!
    @brief Decide average-or-resolve for every heater and simulate the profiles with every selected model.
    @details The decision is made once, with the most reliable selected model (FVM, then lumped, then analytic), and
             applied to all models. A run that is too expensive is reported in sim.profile_error, never raised.
    @param sim Simulation with the steady results already filled in.
    @param progress Optional callback progress(message, fraction).
    @param start Progress fraction at which this stage starts.
    """
    o = sim.options
    p = sim.effective_problem or sim.problem
    # The lumped and analytic models have no time simulation on a board with an outline (the rectangle of the same area is a steady-state device)
    # LPTN and Analytic have no time simulation with a metal block either (the block layer is a steady-state aggregation)
    usable = tuple(m for m in o.models if not (m in RECTANGLE_ONLY and (p.board.has_outline() or blocks.has_blocks(p))))
    left_out = [m for m in o.models if m in RECTANGLE_ONLY and m not in usable]
    if left_out:
        sim.problem_warnings.append(warn("time simulation not run for " + ", ".join(RESULT_MODEL_LABELS.get(m, m) for m in left_out) + " (no time simulation with a metal block or an outline)"))
    ref = next((m for m in TIME_MODELS if m in usable), None)     # The FDM only if nothing else is selected; the 3D solid has no time simulation; the FEM is never the reference
    if ref is None:
        sim.profile_error = ("select the FVM or the FDM (or LPTN/Analytic on a rectangular board) for the time simulation: the FEM runs in time beside one of them but never "
                             "decides, and the 3D solid is steady state only")
        return
    sim.profile_reference = ref
    if progress:
        progress("Thermal response of the heaters", start)
    t0 = time.time()
    try:
        resp = step_response(p, ref, o)
        sim.decisions = profiles.decide(p, resp, o.profile.threshold_c)
        sim.step_response = resp
        for name in usable:
            if name not in TIME_RUN_MODELS:
                continue                                          # the 3D solid: steady state only
            if progress:
                progress(f"Time simulation: {name}", start + 0.1)
            if name == "fem":
                _run_fem_profile(sim, p, o)                       # its own refusals: the other models' results stand
            elif name == "fvm":
                sim.profile_results[name] = profiles.run_fvm(p, sim.decisions, o.profile, o.cell_mm)
            elif name == "fdm":
                sim.profile_results[name] = profiles.run_fdm(p, sim.decisions, o.profile, o.cell_mm)
            elif name == "lumped":
                sim.profile_results[name] = lumped.run_profile(p, sim.decisions, o.profile, o.lumped_rings,
                                                               lumped.cell_for(p, o.cell_mm))
            else:
                sim.profile_results[name] = analytic.run_profile(p, sim.decisions, o.profile,
                                                                 min(max(o.cell_mm, 0.5), 1.0), o.analytic_modes)
    except profiles.ProfileError as exc:
        sim.profile_error = str(exc)
    sim.seconds["profile"] = time.time() - t0


def _run_fem_profile(sim, p, o):
    """!
    @brief The power-profile run of the comparison FEM, with its own refusals: a refusal is a warning that names the FEM and leaves the other models' profiles in place.
    @details The FEM can be refused by the memory guard, by a missing pyamg above the direct limit, by an outline it has no mesh for (a ValueError with the reason), by the work
             limit of the time run (a ProfileError), fail in a step (conjugate gradients that do not converge, a RuntimeError) or be stopped by the user (a cancel is a cancel, not
             a warning: it propagates).
    @param sim Simulation being filled (profile_results, problem_warnings).
    @param p The problem of the run (the effective one).
    @param o SolverOptions.
    @return None.
    @throws femcore.FemCancelled If the user cancelled the run.
    """
    try:
        sim.profile_results["fem"] = profiles.run_fem(p, sim.decisions, o.profile, o.cell_mm, gap_elements=o.fem_gap_elements, refine=float(o.fem_refine),
                                                      memory_fraction=o.memory_fraction)
    except femcore.FemCancelled:
        raise
    except (memory.MemoryGuardError, profiles.ProfileError, ValueError, RuntimeError) as exc:
        # RuntimeError covers femcore.FemUnavailable (no pyamg) and conjugate gradients that do not converge in a step of the run (femcore.Stepper.solve): either way the FEM
        # curve is missing and the other models' curves stand (review: a CG failure used to abort the profiles of every model)
        sim.problem_warnings.append(warn(f"FEM: refused ({exc})"))


def default_options():
    """!
    @brief The solver settings a new project starts with: the defaults of the program (defaults.json plus the user's file).
    @return SolverOptions (the models of the defaults that exist; at least the FVM).
    """
    d = defaults.load()["solver"]
    o = SolverOptions()
    models = tuple(m for m in d.get("models", ()) if m in MODEL_NAMES + COMPARISON_MODELS) or ("fvm",)
    for key, val in (("models", models), ("cell_mm", d.get("cell_mm")), ("linear_solver", d.get("linear_solver")), ("lumped_rings", d.get("lumped_rings")),
                     ("analytic_modes", d.get("analytic_modes")), ("hotspot_c", d.get("hotspot_c"))):
        if val is not None:
            # A hand-edited defaults file may hold 10.0 rings: the integer, as in a project file (otherwise validate() would drop every user value below)
            setattr(o, key, integer_count(val) if key in INTEGER_COUNT_KEYS else val)
    try:
        o.validate()
    except ValueError:                                   # A bad user value: fall back to the built-in settings
        o = SolverOptions()
    return o


def simulate(problem, options=None, progress: Optional[Callable[[str, float], None]] = None):
    """!
    @brief Run the selected models on a problem.
    @param problem A Problem (it is validated first).
    @param options SolverOptions; defaults run all three models with a 1 mm cell.
    @param progress Optional callback progress(message, fraction) called before every model.
    @return Simulation.
    @throws ValueError If the problem or the options are invalid.
    """
    options = options or SolverOptions()
    options.validate()
    # The laminate numbers of the run apply to every network, count and memory estimate made below (laminate.using)
    with laminate.using(*options.laminate_params()), uicontext.using_ui(options.ui):     # The texts of the warnings follow the front end
        return _simulate(problem, options, progress)


def _simulate(problem, options, progress):
    """!
    @brief Body of simulate(), run with the laminate numbers of the options in force.
    @param problem A Problem.
    @param options Validated SolverOptions.
    @param progress Optional callback progress(message, fraction).
    @return Simulation.
    """
    problem.validate()
    # The memory guard: before any array of the size of a model is made. A refused 3D solid next to other models is skipped with a warning (the others still
    # answer); any other refusal raises MemoryGuardError with the cell that fits.
    verdicts = memory.check(problem, options.models, options.cell_mm, fraction=options.memory_fraction, refuse="return", fem_params=options.fem_params())
    skipped = set()
    for v in verdicts:
        if v.verdict == "refuse":
            if v.model in SKIPPABLE_MODELS and len(options.models) > 1:
                skipped.add(v.model)
            else:
                raise memory.MemoryGuardError(v.message)
    guard_warnings = [warn(f"the {RESULT_MODEL_LABELS[v.model]} was not run: {v.message}", ALERT) if v.verdict == "refuse" else warn(v.message) for v in verdicts if v.message]
    # The time simulation of a power profile (profiles.run_fvm / run_fdm at the cell of the run) holds a step factor while the next one is built: about twice a
    # steady solve (measured 1.7 times the law on the profile example at 0.5 mm). Checked now, before the steady solves; a refusal leaves the steady results and
    # says why the time simulation was not run (the step responses run on a cell of at least 2 mm and are smaller).
    profile_verdicts = (memory.check(problem, tuple(m for m in options.models if m in ("fvm", "fdm")), options.cell_mm, fraction=options.memory_fraction,
                                     factor=memory.PROFILE_FACTOR, refuse="return") if problem.has_profiles() else [])
    profile_refused = next((v for v in profile_verdicts if v.verdict == "refuse"), None)
    guard_warnings += [warn(v.message) for v in profile_verdicts if v.exceeds_available and v.verdict != "refuse"]
    sim = Simulation(problem=problem, options=options, problem_warnings=check_input(problem, options.models, options.cell_mm, fem_gap_elements=options.fem_gap_elements)
                     + guard_warnings)
    steady_problem = problem.steady_copy(options.steady_power) if problem.has_profiles() else problem
    computed = problem.board.h_mode == "computed"
    n = len(options.models) + (1 if problem.has_profiles() else 0)
    for k, name in enumerate(options.models):
        if name in skipped:
            continue                                      # Refused by the memory guard (warning already in the list)
        if progress:
            # The model's display name, not its key ('Solving FEM', not 'Solving fem'); the FEM has no inner progress, so say that a large board takes minutes
            progress(f"Solving {RESULT_MODEL_LABELS.get(name, name)}" + (" (assembly and solve: a large board can take minutes)" if name == "fem" else ""), k / n)
        t0 = time.time()
        try:
            sim.results[name], hh, powers = _solve_with_tc(steady_problem, name, options, computed)
            if hh is not None:
                sim.h_used[name] = hh
            if powers is not None:
                sim.power_used[name] = powers
        except (ValueError, femcore.FemUnavailable) as exc:
            if name not in SKIPPABLE_MODELS or len(options.models) == 1:
                if isinstance(exc, femcore.FemUnavailable):
                    raise ValueError(str(exc)) from exc                                          # A refusal like the others: the callers catch ValueError and say the reason
                raise
            sim.problem_warnings.append(warn(f"the {RESULT_MODEL_LABELS[name]} was not run: {exc}", ALERT))   # Too large, no mesh or no pyamg: the other models still answer
            skipped.add(name)
            continue
        sim.seconds[name] = time.time() - t0
    if "fem" in skipped:
        # The live input check already said 'the FEM will be left out' (no mesh, or no pyamg for a large mesh): the run's own 'the FEM was not run: ...' replaces it,
        # so the list says it once
        sim.problem_warnings = [w for w in sim.problem_warnings if not is_fem_left_out(w)]
    if blocks.has_blocks(problem):
        for name, how, accuracy in (
                ("lumped", "one more layer of the ring network",
                 "on the cool side of the FVM, within about 5 % with one pad under the block and up to about 7 % with several pads or a block much smaller than the board "
                 "(tests on 100 × 80 mm two-layer boards)"),
                ("analytic", "a graph of tiles in the Green-function correction",
                 "within about 5 % of the FVM in the tests (one plate on one to four pads)")):
            if name in sim.results:
                sim.results[name].warnings.append(f"the metal block is represented as {how}: {accuracy} (docs/validation.md section 17); steady state only")
    for name, r in sim.results.items():
        # Imported copper (copper.py): the LPTN, Analytic and 3D solid read only the cell fill, the layered models the face conductances; each result says so
        r.warnings.extend(copper.model_warnings(problem, name, options.cell_mm))
    sim.part_warnings = _part_warnings(sim) if sim.results else []
    if computed:
        ref = next((m for m in MODEL_NAMES + COMPARISON_MODELS if m in options.models))
        # Later stages (time simulation, animation) use the coefficients of the reference model, fixed during the cycle
        sim.effective_problem = copy.deepcopy(problem)
        sim.effective_problem.board.h_mode = "manual"
        sim.effective_problem.board.h_top, sim.effective_problem.board.h_bottom = sim.h_used[ref]
    if problem.has_profiles():
        if profile_refused is not None:
            sim.profile_error = f"time simulation not run: {profile_refused.message}"
        else:
            _run_profiles(sim, progress, len(options.models) / n)
    memory.log_peak(verdicts + profile_verdicts)                               # Measured peak of the process next to the estimate: the check of the law on other machines
    if progress:
        progress("Done", 1.0)
    return sim
