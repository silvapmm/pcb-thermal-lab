#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file calculator.py
@brief Power Calculator: the watts a part dissipates, from a temperature you measured.
@details Two independent routes, one per tab (docs/calculators.md, and the Help button of the window):
         * **From the drawn board** (inverse.power_from_temperature / power_band, run in the calculation process): the board you drew (its copper, vias, stack-up, heat transfer)
           is solved at two powers and the power that makes the model read your temperature at the chosen point is found. The copper does not "give" the heat: it decides how
           many kelvin each watt raises at that point (the board resistance shown in the result). Points: the board ring 0.5 to 1.5 mm around the part, the hottest board point or the
           mean under it, the junction (needs the part's theta) or the top of the package (needs theta and the datasheet psi_JT). The result has a band: best case, nominal and
           worst case, and the selector says which one is written into the part.
         * **From a datasheet parameter**: P = (Tj - T_reference) / parameter for a known junction temperature (a sense diode) with psi_JB, psi_JT or theta.
"""

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QTabWidget,
                               QTextBrowser, QVBoxLayout, QWidget)

from .. import defaults
from ..inverse import power_from_theta
from ..results import DISCLAIMER
from .compute import ProcessWorker
from .spinfit import fit_range
from . import a11y
from . import theme as th
from .help import set_themed_page

HELP_FILE = Path(__file__).resolve().parents[1] / "help" / "calculator.html"
DESIGN = (("None (numbers only)", "none", "No design uncertainty: the band covers only the numbers (copper, h, θ, ψJT, reading), not a wrongly drawn board."),
          ("Drawn from the real fabrication files", "cad", "Drawn from the fabrication files: small doubt (20 % of the 'estimated' amplitudes by default)."),
          ("Drawn by hand from the layout", "hand", "Drawn by hand from the layout: half the 'estimated' amplitudes by default."),
          ("Estimated (no layout at hand)", "estimated", "The board is a guess (copper, planes or vias unknown): the full amplitudes of Preferences - Power Calculator."))
POINTS = (("Board temperature 0.5 to 1.5 mm around the part (ring)", "ring",
           "The mean board temperature 0.5 to 1.5 mm outside the package (an approximation of the board point of ψJB, which TI SPRA953 defines at the centre package pin), e.g. a thermocouple on the copper. No datasheet value needed."),
          ("Hottest board point under the part", "max",
           "The hottest copper under the footprint. No datasheet value needed."),
          ("Mean board temperature under the part", "mean", "The mean board temperature under the footprint. No datasheet value needed."),
          ("Junction (needs θ junction-pad)", "junction",
           "The junction itself (sense diode or sensor); adds θ·P between board and junction, so it needs θ junction-pad."),
          ("Top of the package (needs θ and ψJT)", "top",
           "The package top (thermocouple or IR): Ttop = Tj − ψJT·P, Tj = board + θ·P. Needs θ and ψJT."))
CASES = (("Best case (lowest power)", "best", "The lowest plausible power (optimistic end of the band)."),
         ("Nominal", "nominal", "The power from your inputs as typed: the best single estimate."),
         ("Worst case (highest power)", "worst", "The highest plausible power; use it to check margins."))


def _spin(lo, hi, value, decimals, suffix, tip):
    """!
    @brief A spin box with a unit and a tooltip.
    @param lo Minimum.
    @param hi Maximum.
    @param value Initial value.
    @param decimals Decimals.
    @param suffix Unit text.
    @param tip Tooltip.
    @return QDoubleSpinBox.
    """
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    fit_range(s, value)                                   # A loaded value outside the usual range is shown as it is, not clamped
    s.setValue(value)
    s.setSuffix(" " + suffix)
    s.setToolTip(tip)
    s.setKeyboardTracking(False)
    return s


class CalculatorHelp(QDialog):
    """!
    @brief The detailed, formatted help of the power calculator (pcbthermal/help/calculator.html).
    """

    def __init__(self, parent=None):
        """!
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.setWindowTitle("Power Calculator - help")
        self.resize(820, 700)
        lay = QVBoxLayout(self)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.view.setToolTip("How the calculator works: fields, uncertainty band, validation, limits.")
        set_themed_page(self.view, HELP_FILE)
        lay.addWidget(self.view, 1)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(self.reject)
        lay.addWidget(box)


class PowerCalculator(QDialog):
    """!
    @brief Dialog of the power calculator.
    """

    def __init__(self, doc, parent=None):
        """!
        @param doc The Document (its heaters are the parts to choose from).
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.setWindowTitle("Power Calculator")
        self.doc, self.worker, self.out = doc, None, None
        lay = QVBoxLayout(self)
        intro = QLabel("Finds the watts a part dissipates from a temperature you measured. Choose <b>one</b> of the two routes.")
        intro.setToolTip("The routes are independent: fill one. Help explains them.")
        lay.addWidget(intro)
        self.tabs = QTabWidget()
        self.tabs.setToolTip("Route 1 solves your board; route 2 is the datasheet formula. Use one.")
        self.tabs.addTab(self._board_tab(), "Route 1: from the drawn board")
        self.tabs.addTab(self._datasheet_tab(), "Route 2: from a datasheet parameter")
        lay.addWidget(self.tabs, 1)
        bottom = QHBoxLayout()
        self.help_btn = QPushButton("Help")
        self.help_btn.clicked.connect(lambda: CalculatorHelp(self).exec())
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        bottom.addStretch(1)
        bottom.addWidget(self.help_btn)                                      # Help sits right before Close
        bottom.addWidget(self.close_btn)
        lay.addLayout(bottom)
        if not doc.problem.heaters:
            self.compute.setEnabled(False)
            self.result.setText("Draw a heater first.")
        self.heater.currentIndexChanged.connect(self._part_changed)
        self.point.currentIndexChanged.connect(self._point_changed)
        self._part_changed()
        self._point_changed()
        # The window keeps one size for every point: the parameters a point does not use are greyed, not removed
        self.setMinimumSize(self.sizeHint())
        a11y.name_fields(self)                              # Screen readers read the label of each field
        self.case.setAccessibleName("Power to use")

    # ------------------------------------------------------------------ route 1
    def _board_tab(self):
        """!
        @brief The tab of route 1 (the drawn board).
        @return QWidget.
        """
        w = QWidget()
        lay = QVBoxLayout(w)
        note = QLabel("Uses the board in the editor: change the copper, vias or stack-up there and the answer changes.")
        note.setWordWrap(True)
        th.hint(note)
        note.setToolTip("The simulation's board model, run backwards.")
        lay.addWidget(note)
        f = QFormLayout()
        self.heater = QComboBox()
        for k, h in enumerate(self.doc.problem.heaters):
            self.heater.addItem(h.name or f"Heater {k + 1}", k)
        self.heater.setToolTip("The part whose power is unknown; other heaters keep their powers.")
        self.point = QComboBox()
        for label, key, tip in POINTS:
            self.point.addItem(label, key)
            self.point.setItemData(self.point.count() - 1, tip, 3)           # Qt.ToolTipRole: the hint of each option
        self.point.setToolTip("Where you measured (each option has a hint); the last two need datasheet values.")
        self.measured = _spin(-50, 400, 60.0, 1, "°C", "Temperature measured at that point, °C.")
        self.ambient = _spin(-60, 200, self.doc.problem.board.ambient, 1, "°C", "Air temperature during the measurement, °C (default: the board's ambient).")
        self.theta = _spin(0, 5000, 0.0, 2, "K/W", "θ junction-pad, K/W: datasheet junction-to-case (bottom), -lead or -solder point. Never θJA. From the part; used here only.")
        self.psi_jt = _spin(0, 500, 2.0, 2, "K/W", "Datasheet ψJT, K/W (typically 0.3 to 5): Tj − Ttop = ψJT·P; an estimate on your board.")
        self.theta.setProperty("base_tip", self.theta.toolTip())
        self.psi_jt.setProperty("base_tip", self.psi_jt.toolTip())
        self.theta_label = QLabel("θ junction-pad")
        self.psi_label = QLabel("ψJT (datasheet)")
        for label, wd in (("Part", self.heater), ("Measured at", self.point), ("Temperature", self.measured)):
            f.addRow(label, wd)
        f.addRow(self.theta_label, self.theta)
        f.addRow(self.psi_label, self.psi_jt)
        f.addRow("Ambient", self.ambient)
        self.design = QComboBox()
        for label, key, tip in DESIGN:
            self.design.addItem(label, key)
            self.design.setItemData(self.design.count() - 1, tip, 3)
        self.design.setCurrentIndex(max(0, self.design.findData(defaults.value("calculator", "design_level"))))
        self.design.setToolTip("How well the drawn board matches the real one (design uncertainty of the band; amplitudes in Preferences - Power Calculator).")
        f.addRow("Board description", self.design)
        lay.addLayout(f)
        self.band = QCheckBox("Uncertainty band (best case / worst case)")
        self.band.setChecked(True)
        self.band.setToolTip("Also compute best and worst cases (inputs moved to both ends, root sum of squares). About ten times slower, twice again with a board description.")
        self.band.toggled.connect(self.design.setEnabled)                  # The board description only acts on the band: greyed without it
        lay.addWidget(self.band)
        row = QHBoxLayout()
        self.compute = QPushButton("Calculate")
        self.compute.clicked.connect(self._run)
        row.addWidget(self.compute)
        row.addStretch(1)
        lay.addLayout(row)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        self.result.setMinimumHeight(self.result.fontMetrics().lineSpacing() * 9)       # Room for the longest result: the window does not grow when it appears
        self.result.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.MinimumExpanding)
        self.result.setToolTip("Power (best, nominal, worst), readings at the nominal power, board resistance and each source's share.")
        lay.addWidget(self.result)
        row = QHBoxLayout()
        self.case = QComboBox()
        for label, key, tip in CASES:
            self.case.addItem(label, key)
            self.case.setItemData(self.case.count() - 1, tip, 3)
        self.case.setCurrentIndex(1)
        self.case.setToolTip("Power written into the part: best case, nominal or worst case.")
        self.use = QPushButton("Use as the power of this part")
        self.use.setMinimumWidth(240)
        self.use.setToolTip("Write the selected power into the heater (undoable).")
        self.use.setEnabled(False)
        self.use.clicked.connect(self._use)
        row.addWidget(QLabel("Power to use"))
        row.addWidget(self.case, 1)
        row.addWidget(self.use)
        lay.addLayout(row)
        return w

    # ------------------------------------------------------------------ route 2
    def _datasheet_tab(self):
        """!
        @brief The tab of route 2 (a datasheet parameter).
        @return QWidget.
        """
        w = QWidget()
        lay = QVBoxLayout(w)
        note = QLabel("No board model: the datasheet relation P = (Tj − Treference) / parameter. The result updates as you type.")
        note.setWordWrap(True)
        th.hint(note)
        note.setToolTip("Quick; the parameter belongs to the datasheet's test board.")
        lay.addWidget(note)
        f = QFormLayout()
        self.tj = _spin(-50, 500, 100.0, 1, "°C", "Junction temperature, °C (e.g. from a sense diode).")
        self.tref = _spin(-50, 500, 80.0, 1, "°C", "Reference temperature, °C: the board next to the package (ψJB, θJB; the program's ring is 0.5 to 1.5 mm outside it) or the case top (ψJT).")
        self.par = _spin(0.01, 2000, 10.0, 2, "K/W", "Datasheet ψJB, ψJT or θ, K/W; an estimate on your board (ψJB within about 15 % of θJB).")
        self.out2 = QLabel("")
        self.out2.setToolTip("P = (Tj − Treference) / parameter.")
        for label, wd in (("Junction Tj", self.tj), ("Reference point", self.tref), ("Parameter", self.par)):
            f.addRow(label, wd)
        f.addRow("Power", self.out2)
        lay.addLayout(f)
        self.use2 = QPushButton("Use as the power of a part")
        self.use2.setMinimumWidth(260)
        self.use2.setMinimumHeight(30)
        self.use2.clicked.connect(self._use2)
        row = QHBoxLayout()
        row.addWidget(self.use2)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        for wd in (self.tj, self.tref, self.par):
            wd.valueChanged.connect(self._theta)
        self._theta()
        return w

    # ------------------------------------------------------------------ behaviour
    def _part_changed(self, *_):
        """!
        @brief Load the part's junction resistance into the θ field.
        @param _ Ignored (the Qt signal argument).
        """
        k = self.heater.currentData()
        if k is not None and 0 <= k < len(self.doc.problem.heaters):
            self.theta.setValue(self.doc.problem.heaters[k].theta)
        if hasattr(self, "point"):
            self._top_allowed()

    def _point_changed(self, *_):
        """!
        @brief Grey out the parameters the chosen measurement point does not use (θ is used by the junction and the top, ψJT by the top only). They stay in place, so the
               window never changes size when the point changes.
        @param _ Ignored (the Qt signal argument).
        """
        key = self.point.currentData()
        self._top_allowed()
        for wd, on, why in ((self.theta, key in ("junction", "top"), "junction or the top of the package"), (self.psi_jt, key == "top", "top of the package")):
            wd.setEnabled(on)
            label = self.theta_label if wd is self.theta else self.psi_label
            label.setEnabled(on)
            suffix = "" if on else f"\n\nGreyed: not used by this point (used by the {why})."
            wd.setToolTip(wd.property("base_tip") + suffix)

    def _top_allowed(self):
        """!
        @brief Grey the "Top of the package" point for a part that has a heatsink on top, with the reason in its tooltip.
        @details psi_JT of a datasheet is defined for a package with no heatsink, so no split of the power makes the route valid (docs/calculators.md 3).
        """
        k = self.heater.currentData()
        heaters = self.doc.problem.heaters
        blocked = k is not None and 0 <= k < len(heaters) and heaters[k].theta_sa > 0
        i = self.point.findData("top")
        item = self.point.model().item(i)
        if item is not None:
            item.setEnabled(not blocked)
            item.setToolTip(POINTS[i][2] + ("\n\nGreyed: this part has a heatsink on top (θSA set); ψJT of a datasheet is defined without a heatsink." if blocked else ""))
        if blocked and self.point.currentData() == "top":
            self.point.setCurrentIndex(self.point.findData("ring"))

    def _theta(self, *_):
        """!
        @brief Update the datasheet route.
        @param _ Ignored (the value of the Qt signal).
        """
        try:
            self.power2 = power_from_theta(self.tj.value(), self.tref.value(), self.par.value())
            self.out2.setText(f"<b>{self.power2:.3f} W</b>")
            self.use2.setEnabled(bool(self.doc.problem.heaters))
        except ValueError as exc:
            self.power2 = None
            self.out2.setText(str(exc))
            self.use2.setEnabled(False)

    def _run(self):
        """!
        @brief Start the board-model calculation in the calculation process.
        """
        if self.worker is not None and self.worker.isRunning():
            return
        import copy
        self.use.setEnabled(False)
        self.result.setText("Calculating…")
        self.compute.setEnabled(False)
        problem = copy.deepcopy(self.doc.problem)
        k = self.heater.currentData()
        if self.point.currentData() in ("junction", "top"):
            problem.heaters[k].theta = self.theta.value()                  # The θ typed here is used for this calculation only
        self.worker = ProcessWorker("inverse", problem, k, self.measured.value(), self.point.currentData(), self.ambient.value(),
                                    max(self.doc.options.cell_mm, 0.5), self.psi_jt.value(), self.band.isChecked(), {"design_level": self.design.currentData()},
                                    self.doc.options.laminate_params(), "gui")      # The board of the run: same laminate rule as the project
        self.worker.progress.connect(lambda text, _f: self.result.setText(f"Calculating… {text}"))
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._failed)
        self.worker.cancelled.connect(lambda: self._failed("Cancelled."))
        self.worker.start()

    def _done(self, out):
        """!
        @brief Show the calculated power (with its band) and what the model reads at that power.
        @param out Dict of inverse.power_from_temperature or inverse.power_band.
        """
        self.compute.setEnabled(True)
        self.out = out
        st = out.get("at_power", {})
        names = (("board_max", "hottest board point"), ("ring", "board ring"), ("junction", "junction"), ("top", "top of the package"))
        reads = ", ".join(f"{label} {st[key]:.1f} °C" for key, label in names if st.get(key) is not None)
        if "best_w" in out:
            head = (f"<b>Nominal {out['power_w']:.3f} W</b> &nbsp; (best case {out['best_w']:.3f} W, worst case {out['worst_w']:.3f} W)<br>")
            # The design terms are named "design: ..." and listed apart, so the reader sees what comes from the numbers and what from the description of the board
            num = "".join(f"{c['factor']}: {c['low_w']:.2f} to {c['high_w']:.2f} W; " for c in out.get("contributions", []) if not c.get("design"))
            des = "".join(f"{c['factor'][len('design: '):]}: {c['low_w']:.2f} to {c['high_w']:.2f} W; " for c in out.get("contributions", []) if c.get("design"))
            band = f"<br>What each source of doubt moves: {num.rstrip('; ')}."
            if des:
                band += f"<br>Board description ({out.get('uncertainty', {}).get('design_level', '')}): {des.rstrip('; ')}."
        else:
            head, band = f"<b>{out['power_w']:.3f} W</b><br>", ""
        self.result.setText(head + f"reproduces {out['temperature_c']:.1f} °C ({out['runs']} model runs"
                            f"{', linear' if out['linear'] else ', iterated: the heat transfer depends on the temperature'}).<br>"
                            f"At the nominal power the model reads: {reads}.<br>"
                            f"Board resistance of the part at the measured point: <b>{out.get('resistance_k_per_w', 0.0):.1f} K/W</b> (kelvin per watt: set by the copper, vias, stack-up and air; "
                            f"it does not include the heating by the other parts)."
                            + (f"<br>The other parts alone raise this point by <b>{out['other_parts_rise_k']:.1f} K</b> (already taken off before the power is found)."
                               if out.get("other_parts_rise_k", 0.0) > 0.05 else "")
                            + band + f"<br><i>{DISCLAIMER}</i>")
        self.use.setEnabled(True)

    def selected_power(self):
        """!
        @brief The power chosen by the case selector (best case, nominal or worst case).
        @return Watts, or None when there is no result yet.
        """
        if not self.out:
            return None
        key = self.case.currentData()
        if key == "best" and "best_w" in self.out:
            return float(self.out["best_w"])
        if key == "worst" and "worst_w" in self.out:
            return float(self.out["worst_w"])
        return float(self.out["power_w"])

    def _failed(self, message):
        """!
        @brief Show why the calculation failed.
        @param message Error text.
        """
        self.compute.setEnabled(True)
        self.result.setText(message)

    def _use(self):
        """!
        @brief Write the selected power in the heater.
        """
        p = self.selected_power()
        if p is not None:
            self.doc.set_props("heater", self.heater.currentData(), power=p, merge=False)
            self.use.setEnabled(False)

    def _use2(self):
        """!
        @brief Write the power of the datasheet route in the part chosen in route 1.
        """
        if self.power2 is not None and self.heater.currentData() is not None:
            self.doc.set_props("heater", self.heater.currentData(), power=float(self.power2), merge=False)

    def done(self, code):
        """!
        @brief Cancel a running calculation when the dialog closes.
        @param code Dialog result code.
        """
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
        super().done(code)
