#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file panels.py
@brief Side panels: board parameters, element list, inspector and solver settings.
"""

import numpy as np
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QToolTip
import html
import textwrap
import math

from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QApplication, QTableWidget, QTableWidgetItem, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox,
                               QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QProgressBar, QPushButton, QSizePolicy, QSpinBox,
                               QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import copper, fdm, fvm, laminate, memory, solid3d
from .. import defaults
from ..api import SKIPPABLE_MODELS, suggest_cell_mm
from ..model import DIELECTRICS, HEATSINKS, INTERFACES, METALS, PACKAGE_THETA, VIA_FILLS
from ..geometry import polygon_area, rounded_rectangle
from . import a11y, tips
from .document import KINDS
from . import theme as th
from ..checks import fem_cell_for_direct, fem_needs_pyamg, line
from .boxes import CollapsibleBox
from .elided import ElidedLabel
from .spinfit import fit_range, show_value
from .warning_box import WarningAccordion
from ..numfmt import num
from ..results import model_full_label


def _is_rect(pts):
    """!
    @brief True if the points are an axis-aligned rectangle (four corners, two distinct x and two distinct y values).
    @param pts Array (n, 2).
    @return bool.
    """
    if len(pts) != 4:
        return False
    xs, ys = np.unique(np.round(pts[:, 0], 9)), np.unique(np.round(pts[:, 1], 9))
    return len(xs) == 2 and len(ys) == 2 and len({(round(x, 9), round(y, 9)) for x, y in pts}) == 4


# The models whose size the memory guard estimates (the window shows one verdict row for each ticked one); one tuple for the rows, the Auto cell and the checks
GUARDED_MODELS = ("fvm", "fdm", "solid3d", "fem")
_TITLES = {"zone": "Zones", "heater": "Heaters", "heatsink": "Heatsinks", "via": "Vias"}


def compact_combos(root, chars=14):
    """!
    @brief Let the lists of a side panel be narrower than their longest entry (the open list still shows every entry in full).

    @param root  Widget whose QComboBox children are made compact.
    @param chars Width of a closed list, in characters.
    @return Number of lists changed.
    @note A list sized to its longest entry ("Manual input: I give h or θSA", "Horizontal (layer 1 = top faces up)") made the
          Properties and Board panels need about 440 px, so a dock of normal width cut their fields off.
    """
    n = 0
    for c in root.findChildren(QComboBox):
        c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        c.setMinimumContentsLength(chars)
        n += 1
    return n


def _spin(lo, hi, value=0.0, decimals=2, step=0.1, suffix=""):
    """!
    @brief Create a configured QDoubleSpinBox.
    @param lo Minimum.
    @param hi Maximum.
    @param value Initial value.
    @param decimals Decimals shown.
    @param step Single step.
    @param suffix Unit suffix shown after the number.
    @return QDoubleSpinBox.
    """
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    fit_range(s, value)                                 # A loaded value outside the usual range is shown as it is, not clamped
    s.setValue(value)
    s.setKeyboardTracking(False)
    if suffix:
        s.setSuffix(" " + suffix)
    return s


class BoardPanel(QWidget):
    """!
    @brief Board size, outline and environment. The simple stack-up (`stack_box`) and the materials (`materials_box`) are built here but shown in the Stack-up tab.
    """

    draw_outline_requested = Signal()

    def __init__(self, doc, parent=None):
        """!
        @param doc The Document.
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.doc, self._updating = doc, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 8, 4, 8)      # Narrow side margins: the boxes have no frame of their own, and the dock must not scroll sideways at 900 px

        g = CollapsibleBox("Size", "board")                 # The dock is already titled Board
        f = QFormLayout(g.body)
        self.width = _spin(1, 5000, 100, 1, 1, "mm")
        self.height = _spin(1, 5000, 80, 1, 1, "mm")
        self.thickness = _spin(0.05, 100, 1.6, 3, 0.1, "mm")
        self.layers = QSpinBox()
        self.layers.setRange(1, 12)
        self.copper = _spin(1, 20000, 35, 1, 5, "µm")
        self.stack_note = QLabel("")
        self.stack_note.setWordWrap(True)
        th.hint(self.stack_note)
        self.width.setToolTip("Board size along x, mm.")
        self.height.setToolTip("Board size along y, mm.")
        self.thickness.setToolTip("Total board thickness, mm (copper and equal dielectric gaps). Advanced stack-up: the sum of the layers, edited in the Stack-up tab.")
        self.layers.setToolTip("Copper layers (1 to 12); layer 1 is the top face.")
        self.copper.setToolTip("Copper thickness of every layer, µm (17.5 = 0.5 oz, 35 = 1 oz, 70 = 2 oz). Per layer: advanced stack-up.")
        for label, w in (("Width", self.width), ("Height", self.height)):
            f.addRow(label, w)
        lay.addWidget(g)

        # The simple stack-up and the materials are shown in the Stack-up tab (StackupPage.add_parameters); they stay attributes of this panel
        self.stack_box = QGroupBox("Simple stack-up")
        sf = QFormLayout(self.stack_box)
        for label, w in (("Total thickness", self.thickness), ("Copper layers", self.layers), ("Copper per layer", self.copper)):
            sf.addRow(label, w)
        sf.addRow(self.stack_note)

        g = CollapsibleBox("Board outline", "board")
        v = QVBoxLayout(g.body)
        self.outline_label = QLabel("")
        self.outline_label.setWordWrap(True)
        self.outline_label.setToolTip("Board shape inside the width x height box; outside it there is no board. FVM, FDM, 3D solid: any outline; LPTN, Analytic: the rectangle of the same area.")
        self.preset = QComboBox()
        self.preset.setAccessibleName("Preset shape")
        self.preset.addItem("Preset shape…", None)
        for label in ("Rectangle (full box)", "L shape", "T shape", "Circle / ellipse", "Chamfered corners", "Rounded corners"):
            self.preset.addItem(label, label)
        self.preset.setToolTip("Replace the outline by a preset that fits the box; edit the vertices below.")
        self.preset.currentIndexChanged.connect(self._pick_outline)
        self.outline_table = QTableWidget(0, 2)
        self.outline_table.setHorizontalHeaderLabels(["x mm", "y mm"])     # Unit after the name, as every table of the Results
        self.outline_table.setMaximumHeight(140)
        self.outline_table.setToolTip("Outline vertices, mm from the box's lower-left corner. Edit a cell to move one.")
        self.outline_table.itemChanged.connect(self._edit_vertex)
        row = QGridLayout()
        self.v_add = QPushButton("Add vertex")
        self.v_add.setToolTip("Insert a vertex mid-way along the last edge.")
        self.v_del = QPushButton("Remove vertex")
        self.v_del.setToolTip("Remove the selected vertex (at least three remain).")
        self.v_sub = QPushButton("Subdivide")
        self.v_sub.setToolTip("Add a vertex mid-way along every edge.")
        self.v_draw = QPushButton("Draw (O)")
        self.v_draw.setToolTip("Drag a rectangle, or click vertices in polygon mode.")
        # Two rows of two buttons: four in a row made the Board panel about 440 px wide
        for n, w in enumerate((self.v_add, self.v_del, self.v_sub, self.v_draw)):
            row.addWidget(w, n // 2, n % 2)
        self.v_sub.clicked.connect(self._subdivide)
        self.v_add.clicked.connect(self._add_vertex)
        self.v_del.clicked.connect(self._remove_vertex)
        self.v_draw.clicked.connect(self.draw_outline_requested)
        v.addWidget(self.outline_label)
        v.addWidget(self.preset)
        v.addWidget(self.outline_table)
        v.addLayout(row)
        lay.addWidget(g)

        g = CollapsibleBox("Environment", "board")
        f = QFormLayout(g.body)
        self.ambient = _spin(-273, 1000, 25, 1, 1, "°C")
        self.h_mode = QComboBox()
        self.h_mode.addItem("Typed by me", "manual")
        self.h_mode.addItem("Computed (convection + radiation)", "computed")
        self.h_mode.setToolTip("Typed h, or computed per face from the board temperature (natural or forced convection plus radiation, iterated). "
                               "The h top and h bottom boxes are shown only with 'Typed by me'; with 'Computed' the emissivities, air speed and multiplier are shown instead.")
        self.h_top = _spin(0, 1e5, 10, 1, 1, "W/m²K")
        self.h_bottom = _spin(0, 1e5, 15, 1, 1, "W/m²K")
        self.side_on = QCheckBox("Edges lose heat")
        self.h_side = _spin(0, 1e5, 10, 1, 1, "W/m²K")
        # Its own tooltip before the first refresh: `_side_enabled` adds the greyed reason to it (the table of tips is applied later, only to empty tooltips)
        self.h_side.setToolTip("Heat transfer coefficient of the edges, W/m²K (convection plus radiation).")
        self.orientation = QComboBox()
        self.orientation.addItem("Horizontal (layer 1 = top faces up)", "horizontal")
        self.orientation.addItem("Vertical (on its edge)", "vertical")
        self.orientation.setToolTip("Mounting, computed h only. Horizontal: layer 1 faces up (up: Nu = 0.54 Ra^(1/4), down: 0.475 Ra^(1/5)). Vertical: plate correlation, board height.")
        self.natural_form = QComboBox()
        self.natural_form.addItem("General (Churchill and Chu, whole range)", "general")
        self.natural_form.addItem("Laminar (Churchill and Chu, Ra below 1.00E9)", "laminar")
        self.natural_form.setToolTip("Natural convection of a vertical board (computed h). General: Churchill and Chu, whole Ra range (older files). Laminar: their form for Ra below 1.00E9 "
                                     "(new projects; h +6.5 to -10 % of General). Above Ra 1.00E9 (board about 0.5 m) use General.")
        self.emis_top = _spin(0, 1, 0.9, 2, 0.05, "(0 to 1)")
        self.emis_bottom = _spin(0, 1, 0.9, 2, 0.05, "(0 to 1)")
        self.emis_top.setToolTip("Emissivity of the face (0 to 1): solder mask about 0.9, bare copper 0.05 to 0.1.")
        self.emis_bottom.setToolTip(self.emis_top.toolTip())
        self.air_speed = _spin(0, 1000, 0, 2, 0.5, "m/s")
        self.air_speed.setToolTip("Air speed along the board, m/s; 0 = still air (natural convection).")
        self.calibration = _spin(0.01, 100, 1.0, 2, 0.05, "× (factor)")
        self.calibration.setToolTip("Multiplier of the computed convection (not radiation), to fit a measurement. The published plate laws differ by about 20 % (vertical) to 50 % (horizontal, face up).")
        self.computed_rows = []
        f.addRow("Ambient", self.ambient)
        f.addRow("Heat transfer", self.h_mode)
        f.addRow("h top", self.h_top)
        f.addRow("h bottom", self.h_bottom)
        self.manual_rows = [(f.labelForField(self.h_top), self.h_top), (f.labelForField(self.h_bottom), self.h_bottom)]
        self.h_top.setToolTip("Top-face coefficient, W/m²K (convection plus radiation; still air 5 to 15).")
        self.h_bottom.setToolTip("Bottom-face coefficient, W/m²K; usually a little below the top face.")
        for label, w in (("Orientation", self.orientation), ("Vertical natural convection", self.natural_form), ("Emissivity top", self.emis_top),
                         ("Emissivity bottom", self.emis_bottom), ("Air speed", self.air_speed),
                         ("Convection ×", self.calibration)):
            f.addRow(label, w)
            self.computed_rows.append((f.labelForField(w), w))
        f.addRow("", self.side_on)
        f.addRow("h edges", self.h_side)
        lay.addWidget(g)

        g = self.materials_box = QGroupBox("Materials")
        f = QFormLayout(g)
        self.k_cu = _spin(0.01, 10000, 385, 0, 5, "W/mK")
        self.k_th = _spin(0.01, 1000, 0.3, 2, 0.05, "W/mK")
        self.k_ip = _spin(0.01, 1000, 0.9, 2, 0.05, "W/mK")
        self.plating = _spin(1, 1000, 25, 0, 1, "µm")
        self.laminate = QComboBox()
        self.laminate.addItem("Laminate preset…", None)
        for entry in DIELECTRICS:
            self.laminate.addItem(f"{entry[0]}: {num(entry[1])} / {num(entry[2])} W/mK", entry)
        self.laminate.setToolTip("Typical dielectric (indicative): fills k through, k in-plane, density and specific heat of the simple stack-up.")
        self.laminate.currentIndexChanged.connect(self._pick_laminate)
        self.k_cu.setToolTip("Copper conductivity, W/mK (pure copper 385 to 400).")
        self.k_th.setToolTip("Dielectric conductivity across the thickness, W/mK (FR-4 about 0.3): the resistance between layers.")
        self.k_ip.setToolTip("Dielectric conductivity along the plane, W/mK (FR-4 about 0.9).")
        self.plating.setToolTip("Plating thickness of the via barrel, µm (typically 20 to 25).")
        for label, w in (("Copper k", self.k_cu), ("Laminate", self.laminate), ("Dielectric k through", self.k_th), ("Dielectric k in-plane", self.k_ip),
                         ("Via plating", self.plating)):
            f.addRow(label, w)
        self.simple_only = [self.laminate, self.k_th, self.k_ip]
        lay.addStretch(1)

        for w in (self.width, self.height, self.thickness, self.copper, self.ambient, self.h_top,
                  self.h_bottom, self.h_side, self.k_cu, self.k_th, self.k_ip, self.plating,
                  self.emis_top, self.emis_bottom, self.air_speed, self.calibration):
            w.valueChanged.connect(self._apply)
        self.h_mode.currentIndexChanged.connect(self._apply)
        self.orientation.currentIndexChanged.connect(self._apply)
        self.natural_form.currentIndexChanged.connect(self._apply)
        self.layers.valueChanged.connect(self._apply_layers)
        self.side_on.toggled.connect(self._apply)
        doc.changed.connect(self.refresh)
        compact_combos(self)
        self.refresh()

    def refresh(self):
        """!
        @brief Load the values from the document without triggering edits.
        """
        b = self.doc.problem.board
        m = b.materials
        self._updating = True
        self._shown = {}                                       # What each box shows now: _apply writes only the boxes whose value differs
        self._put(self.width, b.width * 1000)
        self._put(self.height, b.height * 1000)
        # The masks of imported copper have the extent of the board they were read for: the size is fixed until the Gerber files are imported again
        locked = self.doc.problem.imported is not None
        for w in (self.width, self.height):
            w.setEnabled(not locked)
        self.width.setToolTip("Board size along x in millimetres." + ("\n\nGreyed: the copper was imported for this size; change the Gerber files and import again." if locked else ""))
        self.height.setToolTip("Board size along y in millimetres." + ("\n\nGreyed: the copper was imported for this size; change the Gerber files and import again." if locked else ""))
        self._put(self.thickness, b.thickness * 1000)
        self._put(self.layers, b.layers)
        self._put(self.copper, b.copper_thickness[0] * 1e6)
        advanced = b.is_advanced()
        self._put(self.thickness, b.total_thickness() * 1000)
        # Advanced stack-up: thickness, copper per layer and the dielectric are set layer by layer in the table, so those rows are hidden (not just greyed);
        # the number of layers, the copper conductivity and the via plating still apply
        for w in [self.thickness, self.copper] + self.simple_only:
            w.setEnabled(not advanced)
            w.setVisible(not advanced)
            label = w.parent().layout().labelForField(w) if w.parent() is not None and w.parent().layout() is not None else None
            if label is not None:
                label.setVisible(not advanced)
        self.stack_box.setTitle("Stack-up (layer by layer in the table)" if advanced else "Simple stack-up")
        self.stack_note.setVisible(not advanced)
        self.stack_note.setText("Advanced stack-up: thickness, copper and dielectrics are set layer by layer in the Stack-up tab." if advanced
                                else "Simple stack-up: equal gaps. For different copper weights or dielectrics choose Advanced in the Stack-up list at the top of this tab.")
        self._put(self.ambient, b.ambient)
        self._put(self.h_top, b.h_top)
        self._put(self.h_bottom, b.h_bottom)
        self.h_mode.setCurrentIndex(max(self.h_mode.findData(b.h_mode), 0))
        self.orientation.setCurrentIndex(max(self.orientation.findData(b.orientation), 0))
        self.natural_form.setCurrentIndex(max(self.natural_form.findData(b.natural_form), 0))
        self.natural_form.setEnabled(b.orientation == "vertical")      # The form only enters the vertical-plate correlation
        self._put(self.emis_top, b.emissivity_top)
        self._put(self.emis_bottom, b.emissivity_bottom)
        self._put(self.air_speed, b.air_speed)
        self._put(self.calibration, b.h_calibration)
        self._show_modes(b.h_mode)
        self.side_on.setChecked(b.h_side is not None)
        self._put(self.h_side, b.h_side or 10.0)
        self._side_enabled(b.h_side is not None)
        self._put(self.k_cu, m.k_copper)
        self._put(self.k_th, m.k_fr4_through)
        self._put(self.k_ip, m.k_fr4_inplane)
        self._put(self.plating, b.via_plating * 1e6)
        self._fill_outline(b)
        self._updating = False

    def _put(self, widget, value):
        """!
        @brief Show a stored value in a box, widening the box if the value is outside its range, and remember what the box shows.
        @param widget The spin box.
        @param value The stored value, in the unit of the box.
        """
        show_value(widget, value)
        self._shown[widget] = widget.value()

    def _edited(self, widget):
        """!
        @brief Whether the user changed a box since the last load from the document (a greyed or hidden box never counts: it cannot be edited).
        @param widget The spin box.
        @return bool True when its value differs from what it showed after the load.
        """
        return widget.isEnabled() and widget.value() != self._shown.get(widget)

    def _side_enabled(self, on):
        """!
        @brief Enable the edge coefficient with the 'Edges lose heat' box, and say in its tooltip why it is greyed.
        @param on True when the edges lose heat.
        """
        self.h_side.setEnabled(on)
        if self.h_side.property("base_tip") is None:                   # First time: remember the tooltip of the table of tips
            self.h_side.setProperty("base_tip", self.h_side.toolTip())
        base = self.h_side.property("base_tip")
        self.h_side.setToolTip(base if on else base + "\n\nGreyed: the edges are insulated; tick 'Edges lose heat' to use this coefficient.")

    def _show_modes(self, mode):
        """!
        @brief Show the controls of the chosen heat-transfer mode (typed values or computed from correlations).
        @param mode "manual" or "computed".
        """
        computed = mode == "computed"
        # The typed h only matters when typed: in computed mode it is just the starting guess of the iteration, so it is hidden
        for label, w in self.manual_rows:
            w.setVisible(not computed)
            if label is not None:
                label.setVisible(not computed)
        for label, w in self.computed_rows:
            w.setVisible(computed)
            if label is not None:
                label.setVisible(computed)

    def _apply(self, *_):
        """!
        @brief Write the control values to the document.
        @param _ Ignored (extra arguments of the Qt signal).
        """
        if self._updating:
            return
        b = self.doc.problem.board
        self._side_enabled(self.side_on.isChecked())
        self._show_modes(self.h_mode.currentData())

        # Only the boxes the user changed are written: a stored value that a box shows rounded (or could not hold) is never written back by an edit of another box
        def mutate(project):
            bd = project.problem.board
            ed = self._edited
            if ed(self.width):
                bd.width = self.width.value() / 1000
            if ed(self.height):
                bd.height = self.height.value() / 1000
            if not bd.is_advanced():                           # In the advanced stack-up these come from the Stack-up tab
                if ed(self.thickness):
                    bd.thickness = self.thickness.value() / 1000
                if ed(self.copper):
                    bd.copper_thickness = [self.copper.value() * 1e-6] * bd.layers
            for box, attr in ((self.ambient, "ambient"), (self.h_top, "h_top"), (self.h_bottom, "h_bottom"), (self.emis_top, "emissivity_top"),
                              (self.emis_bottom, "emissivity_bottom"), (self.air_speed, "air_speed"), (self.calibration, "h_calibration")):
                if ed(box):
                    setattr(bd, attr, box.value())
            if ed(self.h_side) or (bd.h_side is None) == self.side_on.isChecked():
                bd.h_side = self.h_side.value() if self.side_on.isChecked() else None
            bd.h_mode, bd.orientation = self.h_mode.currentData(), self.orientation.currentData()
            bd.natural_form = self.natural_form.currentData()
            if ed(self.plating):
                bd.via_plating = self.plating.value() * 1e-6
            if ed(self.k_cu):
                bd.materials.k_copper = self.k_cu.value()
            if not bd.is_advanced():
                if ed(self.k_th):
                    bd.materials.k_fr4_through = self.k_th.value()
                if ed(self.k_ip):
                    bd.materials.k_fr4_inplane = self.k_ip.value()

        self.doc.edit("Board parameters", mutate, merge_key="board")

    def _fill_outline(self, b):
        """!
        @brief Show the outline of the board in the label and the vertex table.
        @param b The Board.
        """
        t = self.outline_table
        t.blockSignals(True)
        t.setRowCount(0)
        if b.has_outline():
            o = np.asarray(b.outline) * 1000.0
            t.setRowCount(len(o))
            for r, (x, y) in enumerate(o):
                for c, val in enumerate((x, y)):
                    t.setItem(r, c, QTableWidgetItem(f"{val:.3f}"))
            self.outline_label.setText(f"Polygon: {len(o)} vertices, area {b.board_area() * 1e6:.1f} mm² "
                                       f"({100.0 * b.board_area() / (b.width * b.height):.0f} % of the box).")
        else:
            self.outline_label.setText("Rectangle: the whole width x height box. Choose a preset or draw an outline for other shapes.")
        t.blockSignals(False)
        for w in (self.outline_table, self.v_add, self.v_del, self.v_sub):
            w.setEnabled(b.has_outline())

    def _preset_polygon(self, name):
        """!
        @brief Vertices of a preset outline fitted to the box.
        @param name Preset label.
        @return List of [x, y] in mm, or None for the full rectangle.
        """
        b = self.doc.problem.board
        W, H = b.width * 1000.0, b.height * 1000.0
        if name.startswith("Rectangle"):
            return None
        if name == "L shape":
            return [[0, 0], [W, 0], [W, H / 2], [W / 2, H / 2], [W / 2, H], [0, H]]
        if name == "T shape":
            return [[0, H / 2], [W / 3, H / 2], [W / 3, 0], [2 * W / 3, 0], [2 * W / 3, H / 2], [W, H / 2], [W, H], [0, H]]
        if name == "Circle / ellipse":
            return [[W / 2 * (1 + math.cos(2 * math.pi * k / 32)), H / 2 * (1 + math.sin(2 * math.pi * k / 32))] for k in range(32)]
        c = 0.15 * min(W, H)
        if name == "Rounded corners":
            return rounded_rectangle(W, H, c)
        return [[c, 0], [W - c, 0], [W, c], [W, H - c], [W - c, H], [c, H], [0, H - c], [0, c]]

    def _pick_outline(self, _index):
        """!
        @brief Apply a preset outline.
        @param _index Ignored.
        """
        name = self.preset.currentData()
        if name is None or self._updating:
            return
        self.doc.set_outline(self._preset_polygon(name))
        self.preset.setCurrentIndex(0)

    def _vertices(self):
        """!
        @brief The vertices in the table.
        @return List of [x, y] in mm, or None if a cell is not a number.
        """
        t = self.outline_table
        try:
            return [[float(t.item(r, c).text().replace(",", ".")) for c in (0, 1)] for r in range(t.rowCount())]     # A decimal comma is read as a point
        except (ValueError, AttributeError):
            return None

    def _edit_vertex(self, _item):
        """!
        @brief A vertex was edited: apply the table if it is a valid outline, otherwise restore it.
        @param _item The changed QTableWidgetItem (ignored).
        """
        if self._updating:
            return
        pts = self._vertices()
        b = self.doc.problem.board
        if pts is not None:
            probe = np.asarray(pts) / 1000.0
            from ..geometry import polygon_is_simple
            if len(probe) >= 3 and polygon_is_simple(probe) and polygon_area(probe) > 0 and probe.min() >= 0 \
                    and probe[:, 0].max() <= b.width and probe[:, 1].max() <= b.height:
                self.doc.set_outline(pts)
                return
        self._fill_outline(b)                                 # Not a valid outline: show the stored one again

    def _subdivide(self):
        """!
        @brief Insert a vertex in the middle of every edge of the outline.
        """
        pts = self._vertices()
        if pts and len(pts) < 2000:
            out = []
            for a, b in zip(pts, pts[1:] + pts[:1]):
                out += [a, [(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0]]
            self.doc.set_outline(out)

    def _add_vertex(self):
        """!
        @brief Insert a vertex in the middle of the last edge.
        """
        pts = self._vertices()
        if pts:
            mid = [(pts[-1][0] + pts[0][0]) / 2.0, (pts[-1][1] + pts[0][1]) / 2.0]
            self.doc.set_outline(pts + [mid])

    def _remove_vertex(self):
        """!
        @brief Remove the selected vertex (the last one if none is selected).
        """
        pts = self._vertices()
        if pts and len(pts) > 3:
            row = self.outline_table.currentRow()
            del pts[row if 0 <= row < len(pts) else -1]
            self.doc.set_outline(pts)

    def _pick_laminate(self, _index):
        """!
        @brief Apply a dielectric preset to the simple stack-up.
        @param _index Ignored (the combo index).
        """
        entry = self.laminate.currentData()
        if entry is None or self._updating:
            return

        def mutate(project):
            m = project.problem.board.materials
            m.k_fr4_through, m.k_fr4_inplane, m.rho_fr4, m.cp_fr4 = entry[1:]

        self.doc.edit("Laminate material", mutate)
        self.laminate.setCurrentIndex(0)

    def _apply_layers(self, n):
        """!
        @brief Change the number of layers.
        @param n New layer count.
        """
        if not self._updating and n != self.doc.problem.board.layers:
            self.doc.set_layers(n)


class ElementList(QWidget):
    """!
    @brief Tree of all elements, kept in sync with the canvas selection.
    """

    selection_requested = Signal(list)

    def __init__(self, doc, parent=None):
        """!
        @param doc The Document.
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.doc, self._updating = doc, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        # The filter is a view setting only: it is never saved in the project and never changes the document
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter elements")
        self.filter.setClearButtonEnabled(True)
        self.filter.setToolTip("Show only the elements whose name, type, layer or value contains the text (Ctrl+F; Esc clears; Down goes to the first match).")
        self.filter.setAccessibleName("Filter elements")
        self.filter.textChanged.connect(self.apply_filter)
        self.filter.installEventFilter(self)
        lay.addWidget(self.filter)
        # One line under the field, shown only when it has something to say: no row matches, or the selection (made on the board) is hidden by the filter
        self.hint = QLabel("")
        self.hint.setWordWrap(True)                  # A narrow dock wraps it instead of widening the dock
        th.hint(self.hint)
        self.hint.hide()
        lay.addWidget(self.hint)
        self._open_before = None                     # The open/closed state of the groups before the filter was typed, given back when it is cleared
        # A different project (New, Open, Import of another board) starts without a filter, like the layer; an edit or a re-import keeps it
        doc.project_replaced.connect(self.filter.clear)
        self.tree = QTreeWidget()
        self.tree.setToolTip("Every zone, heater, heatsink and via. Click to select on the board; right-click for actions.")
        self.tree.setHeaderLabels(["Element", "Layer", "Value"])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setRootIsDecorated(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemSelectionChanged.connect(self._on_selection)
        lay.addWidget(self.tree)
        doc.changed.connect(self.refresh)
        self.refresh()

    def eventFilter(self, obj, event):
        """!
        @brief Keys of the filter field: Esc clears it, Down goes to the first match (letters stay in the field).
        @param obj Watched object.
        @param event The event.
        @return True when the key was handled here.
        """
        if obj is self.filter and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape and self.filter.text():
                self.filter.clear()
                return True
            if event.key() == Qt.Key_Down:
                first = self._first_match()
                if first is not None:
                    self.tree.setFocus()
                    self.tree.setCurrentItem(first)
                return True
        return super().eventFilter(obj, event)

    def focus_filter(self):
        """!
        @brief Put the keyboard in the filter field with its text selected (Ctrl+F).
        """
        self.filter.setFocus()
        self.filter.selectAll()

    def _first_match(self):
        """!
        @brief First visible element row.
        @return QTreeWidgetItem or None.
        """
        for t in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(t)
            for c in range(top.childCount()):
                if not top.child(c).isHidden():
                    return top.child(c)
        return None

    def apply_filter(self, text=None):
        """!
        @brief Hide the element rows that do not match the filter (a group stays while a child matches); the selection is kept.
        @param text Filter text; None reads the field. Words are separated by blanks and all must be found in the row
               (name, type, layer, value), case-insensitive.
        """
        words = (self.filter.text() if text is None else text).lower().split()
        self.tree.setUpdatesEnabled(False)
        tops = [self.tree.topLevelItem(t) for t in range(self.tree.topLevelItemCount())]
        if words and self._open_before is None:
            # The filter opens the groups that hold a match: remember what the user had open, to give it back when the filter is cleared
            self._open_before = [top.isExpanded() for top in tops]
        elif not words and self._open_before is not None:
            for top, was in zip(tops, self._open_before):
                top.setExpanded(was)
            self._open_before = None
        for t in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(t)
            kind = (top.data(0, Qt.UserRole + 1) or "")
            shown = 0
            for c in range(top.childCount()):
                ch = top.child(c)
                hay = " ".join([kind] + [ch.text(i) for i in range(3)]).lower()
                ok = all(w in hay for w in words)
                ch.setHidden(not ok)
                shown += ok
            # A group with no match is hidden; with a filter on, a group with a match is opened to show it
            top.setHidden(bool(words) and shown == 0)
            if words and shown:
                top.setExpanded(True)
        self.tree.setUpdatesEnabled(True)
        self._update_hint()

    def _update_hint(self):
        """!
        @brief Show the line under the field when no row matches or when selected elements are hidden by the filter (the filter is kept: it is the user's text).
        """
        msg = ""
        if self.filter.text().split():
            visible = hidden_sel = 0
            for t in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(t)
                for c in range(top.childCount()):
                    ch = top.child(c)
                    if ch.isHidden():
                        hidden_sel += ch.isSelected()
                    else:
                        visible += 1
            if visible == 0:
                msg = "No elements match the filter (Esc clears it)."
            elif hidden_sel:
                msg = (f"{hidden_sel} selected element{'s are' if hidden_sel > 1 else ' is'} hidden by the filter (Esc in the field clears it).")
        self.hint.setText(msg)
        self.hint.setVisible(bool(msg))

    def refresh(self):
        """!
        @brief Rebuild the tree from the document, keeping the selection.
        """
        # Every selected row, also those the filter hides (selectedItems() leaves hidden rows out, and a board selection must survive an edit made while filtered)
        sel = {it.data(0, Qt.UserRole) for it in self._rows() if it.isSelected()}
        self._updating = True
        self.tree.clear()
        pr = self.doc.problem
        for kind in KINDS:
            lst = getattr(pr, {"zone": "zones", "heater": "heaters", "heatsink": "heatsinks", "via": "vias"}[kind])
            top = QTreeWidgetItem([f"{_TITLES[kind]} ({len(lst)})"])
            top.setFlags(top.flags() & ~Qt.ItemIsSelectable)
            top.setData(0, Qt.UserRole + 1, f"{kind} {_TITLES[kind]}")      # The type words searched by the filter
            self.tree.addTopLevelItem(top)
            for i, el in enumerate(lst):
                if kind == "via":
                    row = [el.name or f"V{i + 1}", "all", f"Ø {el.diameter * 1000:.2f} mm"]
                else:
                    # Only the attribute of this kind exists, so pick it explicitly
                    if kind == "zone":
                        value = f"fill {el.fill:.2f}"
                    elif kind == "heater":
                        value = f"{el.power:.2f} W"
                    else:
                        value = f"+{num(el.h_extra)} W/m²K"
                    row = [el.name or f"{kind} {i + 1}", str(el.layer + 1), value]
                child = QTreeWidgetItem(row)
                child.setData(0, Qt.UserRole, (kind, i))
                top.addChild(child)
                if (kind, i) in sel:
                    child.setSelected(True)
            top.setExpanded(len(lst) <= 12)
        head = self.tree.header()
        fm = head.fontMetrics()
        for c in range(3):
            self.tree.resizeColumnToContents(c)
            # Never narrower than the header text with the padding of the theme's header style (8 px a side) and the sort arrow: an empty list cut 'Layer' to 'Laye'
            label = self.tree.headerItem().text(c)
            head.resizeSection(c, max(head.sectionSize(c), fm.horizontalAdvance(label) + 24))
        self._updating = False
        # A new element made while the filter is on is shown only if it matches (the filter is re-applied after every edit)
        if self.filter.text():
            self.apply_filter()

    def _rows(self):
        """!
        @brief Every element row of the tree, hidden or not.
        @return List of QTreeWidgetItem.
        """
        return [top.child(c) for top in (self.tree.topLevelItem(t) for t in range(self.tree.topLevelItemCount())) for c in range(top.childCount())]

    def selected(self):
        """!
        @brief Selected elements (the visible rows only: the tree's own actions never act on a row the filter hides).
        @return List of (kind, index).
        """
        return [it.data(0, Qt.UserRole) for it in self.tree.selectedItems() if it.data(0, Qt.UserRole)]

    def set_selected(self, items):
        """!
        @brief Select elements without sending a request back to the canvas.
        @param items Iterable of (kind, index).
        """
        want = set(items)
        self._updating = True
        self.tree.clearSelection()
        for t in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(t)
            for c in range(top.childCount()):
                ch = top.child(c)
                if ch.data(0, Qt.UserRole) in want:
                    ch.setSelected(True)
        self._updating = False
        self._update_hint()                          # A selection made on the board may be hidden by the filter: say so

    def _on_selection(self):
        """!
        @brief Ask the canvas to select what the user clicked in the list.
        """
        if not self._updating:
            self.selection_requested.emit(self.selected())
            self._update_hint()

    def _menu(self, pos):
        """!
        @brief Context menu with duplicate and delete.
        @param pos Click position in the tree.
        """
        sel = self.selected()
        if not sel:
            return
        m = QMenu(self)
        m.addAction("Duplicate", lambda: self.doc.duplicate(sel))
        m.addAction("Delete", lambda: self.doc.delete(sel))
        m.exec(self.tree.viewport().mapToGlobal(pos))


class Inspector(QWidget):
    """!
    @brief Property editor of the selected element.
    """

    def __init__(self, doc, parent=None):
        """!
        @param doc The Document.
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.doc, self.selection, self._updating = doc, [], False
        self._form_selection = None                # The selection the current form was built for
        self._manual_as = {}                       # (kind, index) -> "h" or "rsa": which value a manual-input heatsink is typed as
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(8, 8, 8, 8)
        self.form_host = QWidget()
        self.lay.addWidget(self.form_host)
        self.lay.addStretch(1)
        doc.changed.connect(self.rebuild)
        self.rebuild()

    def set_selection(self, items):
        """!
        @brief Show the properties of a selection.
        @param items List of (kind, index).
        """
        self.selection = list(items)
        self.rebuild()

    def rebuild(self):
        """!
        @brief Rebuild the form for the current selection and the current document values.
        """
        self._updating = True
        # An edit rebuilds the whole form, which destroyed the field that had the keyboard focus (and the one Tab had just moved to): the
        # focus fell to the tab bar, so Tab and Enter could not be used to go through the fields. The position of the focused field in
        # the focus chain is kept and given back to the same field of the new form when the selection is the same
        focus_at = self._focus_position() if self.selection == self._form_selection else None
        old = self.form_host
        self.form_host = QWidget()
        self.lay.replaceWidget(old, self.form_host)
        old.hide()
        old.deleteLater()
        lay = QFormLayout(self.form_host)
        lay.setContentsMargins(0, 0, 0, 0)
        pr = self.doc.problem
        valid = [(k, i) for k, i in self.selection if i < self.doc.count(k)]
        if not valid:
            lbl = QLabel("Select an element on the board or in the list to edit its properties.")
            lbl.setWordWrap(True)
            lbl.setEnabled(False)
            lay.addRow(lbl)
        elif len(valid) > 1:
            lay.addRow(QLabel(f"{len(valid)} elements selected"))
            movable = [(k, i) for k, i in valid if k in ("zone", "heater")]
            if movable:
                combo = self._layer_combo(None)
                combo.setToolTip("Move the selected zones and heaters to this layer.")
                combo.currentIndexChanged.connect(lambda idx, m=movable: self._set_layers(m, idx))
                lay.addRow("Move to layer", combo)
        else:
            kind, i = valid[0]
            root = lay                                         # The sections below are boxes inside this form

            def box(title, tip="", host=root):
                """Add a titled box to the form and return the form inside it (each box groups the fields that belong together)."""
                g = CollapsibleBox(title, "properties", tip=tip)        # The state of each box is kept by key: this form is rebuilt on every edit
                host.addRow(g)
                return QFormLayout(g.body)

            el = getattr(pr, {"zone": "zones", "heater": "heaters", "heatsink": "heatsinks", "via": "vias"}[kind])[i]
            lay = head = box(kind.capitalize())                 # Name, layer and type of the element (the first box of the mock-up)
            name = QLineEdit(el.name)
            name.setPlaceholderText(f"{kind.capitalize()} {i + 1}")     # An element without a name is listed and warned about under this name
            name.editingFinished.connect(lambda: self.doc.set_props(kind, i, "Rename", name=name.text()))
            lay.addRow("Name", name)
            if kind != "via":
                lay.addRow("Layer", self._layer_combo(el.layer, outer_only=(kind == "heatsink"),
                                                       cb=lambda idx: self._set_layers([(kind, i)], idx)))
            if kind == "zone":
                lay = box("Copper")
                w = _spin(0, 1, el.fill, 2, 0.05)
                w.setToolTip("Copper fill fraction in the polygon (1 = solid, 0.5 = hatched or half filled).")
                w.valueChanged.connect(lambda v: self.doc.set_props(kind, i, fill=v))
                lay.addRow("Copper fill", w)
            elif kind == "heater":
                comp = el.is_component()
                typ = QComboBox()
                typ.addItem("Heat source", "source")
                typ.addItem("Component", "component")
                typ.setCurrentIndex(1 if comp else 0)
                typ.setToolTip("Heat source: a power in W over a footprint, optionally with an interface. Component: junction, package, optional heatsink on top. "
                               "Switching to a source clears the component fields (undoable).")

                def switch_type(_i, c=typ):
                    want = c.currentData()
                    if want == "source" and comp:
                        self.doc.set_props(kind, i, role="source", theta=0.0, tj_max=0.0, psi_jb=0.0, power_tc=0.0, theta_jc_top=0.0, theta_sa=0.0, interface=0.0,
                                           contact_area=0.0, pad_thickness=0.0, pad_k=0.0, family="", heatsink="", merge=False)
                    elif want == "component" and not comp:
                        self.doc.set_props(kind, i, role="component", merge=False)

                typ.currentIndexChanged.connect(switch_type)
                head.addRow("Type", typ)
                lay = box("Power")
                w = _spin(0, 1000, el.power, 3, 0.1, "W")
                w.valueChanged.connect(lambda v: self.doc.set_props(kind, i, power=v))
                w.setToolTip("Power dissipated by the part, W.")
                lay.addRow("Power", w)
                if not comp:
                    base_form = box("Interface under the source", "Layer between the heater and the copper (solder, paste, adhesive); none = direct contact.")
                    self._pad_rows(base_form, kind, i, el, heater=True, base=True)
                    theta_now = el.junction_theta()
                    info = QLabel(f"Resistance over the footprint: {theta_now:.2f} K/W" if theta_now > 0 else "Direct contact: the source is at the board temperature.")
                    info.setWordWrap(True)                 # Unwrapped, this sentence made the Properties panel 354 px wide: a horizontal scroll bar in a 322 to 340 px dock
                    info.setToolTip("Interface resistance over the footprint: source temperature = hottest board point under it + this × power.")
                    base_form.addRow(info)
                else:
                    lay = box("Junction")
                    fam = QComboBox()
                    fam.addItem("Custom", "")
                    for entry in PACKAGE_THETA:
                        fam.addItem(entry[0], entry[0])
                    fam.setCurrentIndex(max(fam.findData(el.family), 0))
                    fam.setToolTip("Package family: fills typical θ junction-pad, θJC(top) and Tj max (indicative, a library in Preferences). Prefer datasheet numbers.")
                    typical = QLabel("")
                    typical.setWordWrap(True)
                    th.hint(typical)
                    typical.setToolTip("Typical values and note of the family, from the library.")
                    entry = next((e for e in PACKAGE_THETA if e[0] == el.family), None)
                    typical.setText(f"Typical for {entry[0]}: θ junction-pad {num(entry[1])} K/W, θJC(top) {num(entry[2])} K/W, Tj max {num(entry[3])} °C." if entry else
                                    "Custom: no typical values applied. Type the datasheet numbers below.")
                    if entry and entry[4]:
                        typical.setToolTip(entry[4])                       # The note and the source of the library entry

                    def pick_family(_idx, c=fam):
                        e = next((x for x in PACKAGE_THETA if x[0] == c.currentData()), None)
                        if e is None:
                            self.doc.set_props(kind, i, family="", merge=False)
                        else:                                            # The typical values of the library go into the part
                            fields = dict(theta=e[1], theta_jc_top=e[2], family=e[0])
                            if e[3] > 0:
                                fields["tj_max"] = e[3]
                            self.doc.set_props(kind, i, merge=False, **fields)

                    fam.currentIndexChanged.connect(pick_family)
                    lay.addRow("Package family", fam)
                    lay.addRow(typical)
                    t = _spin(0, 5000, el.theta, 2, 0.5, "K/W")
                    t.valueChanged.connect(lambda v: self.doc.set_props(kind, i, theta=v))
                    t.setToolTip("Junction-to-pad resistance, K/W: θJC(bot), a MOSFET's RθJC, θJ-L, Rth j-sp. Never θJA. Worst case: all power enters the board. "
                                 "Only θJB or ψJB: use ψJB below; none: a family value or 0 (board temperature only).")
                    lay.addRow("θ junction-pad", t)
                    tj = _spin(0, 500, el.tj_max, 1, 5, "°C")
                    tj.setSpecialValueText("no limit")                       # 0 = no limit (it read "0.0 °C", a junction limit of zero degrees)
                    tj.setToolTip("Maximum junction temperature, °C (0 = no limit); the report gives margin and power limit.")
                    tj.valueChanged.connect(lambda v: self.doc.set_props(kind, i, tj_max=v))
                    lay.addRow("Tj max", tj)
                    psi = _spin(0, 500, el.psi_jb, 2, 0.5, "K/W")
                    psi.setSpecialValueText("not used")
                    psi.setToolTip("ψJB, K/W (0 = not used): Tj = mean board temperature 0.5 to 1.5 mm around the package + ψJB·P. Use when there is no junction-to-pad θ.")
                    psi.valueChanged.connect(lambda v: self.doc.set_props(kind, i, psi_jb=v))
                    lay.addRow("ψJB", psi)
                    tc = _spin(-5, 5, el.power_tc * 100.0, 3, 0.1, "%/K")
                    tc.setToolTip("Power coefficient, %/K (0 = constant; MOSFET Rds(on) 0.3 to 0.7): P = P0 (1 + tc (Tj − 25 °C)). Thermal runaway is warned. Steady state only.")
                    tc.valueChanged.connect(lambda v: self.doc.set_props(kind, i, power_tc=v / 100.0))
                    lay.addRow("Power coefficient", tc)
                    lay = box("Heatsink on the package")
                    # Two lists: the heatsink and the air flow it was catalogued at (only the flows the catalogue gives); the stored name is "heatsink, flow"
                    kinds = []
                    for e in HEATSINKS:
                        if e[3] not in kinds:
                            kinds.append(e[3])
                    cur = next((e for e in HEATSINKS if e[0] == el.heatsink), None)
                    hs = QComboBox()
                    hs.addItem("None (no heatsink)", "none")
                    for k_ in kinds:
                        hs.addItem(k_, k_)
                    hs.addItem("Custom", "custom")
                    hs.setCurrentIndex(hs.findData(cur[3]) if cur else (hs.findData("custom") if el.theta_sa > 0 else 0))
                    hs.setToolTip("Typical heatsink on the package (library in Preferences): fills θSA below, editable. None: all power to the board. Custom: type θSA. "
                                  "Catalogue values hold for their test conditions.")
                    flow = QComboBox()
                    if cur:
                        for e in HEATSINKS:
                            if e[3] == cur[3]:
                                flow.addItem(f"{e[4]}: {num(e[1])} K/W", e[0])
                        flow.setCurrentIndex(max(flow.findData(cur[0]), 0))
                    flow.setToolTip("Air flow of the catalogue θSA (only those listed for this heatsink). The board's air speed does not change θSA.")
                    hs_note = QLabel("")
                    hs_note.setWordWrap(True)
                    th.hint(hs_note)
                    hs_note.setToolTip("Catalogue value and source for this heatsink and flow.")
                    hs_note.setText(f"Catalogue: {cur[0]}, {num(cur[1])} K/W." if cur else
                                    ("Custom: your own θSA." if el.theta_sa > 0 else "No heatsink: all the power enters the board (worst case)."))
                    if cur:
                        hs_note.setToolTip(cur[2])                         # The source and the test conditions

                    def pick_heatsink(_idx, c=hs):
                        key = c.currentData()
                        if key == "none":
                            self.doc.set_props(kind, i, theta_sa=0.0, heatsink="", merge=False)
                        elif key == "custom":
                            self.doc.set_props(kind, i, heatsink="", merge=False)
                        else:                                             # The first catalogued flow of the heatsink
                            e = next(x for x in HEATSINKS if x[3] == key)
                            self.doc.set_props(kind, i, theta_sa=e[1], heatsink=e[0], merge=False)

                    def pick_flow(_idx, c=flow):
                        e = next((x for x in HEATSINKS if x[0] == c.currentData()), None)
                        if e is not None:
                            self.doc.set_props(kind, i, theta_sa=e[1], heatsink=e[0], merge=False)

                    hs.currentIndexChanged.connect(pick_heatsink)
                    flow.currentIndexChanged.connect(pick_flow)
                    lay.addRow("Heatsink", hs)
                    if cur:
                        lay.addRow("Air flow", flow)
                    lay.addRow(hs_note)
                    sa = _spin(0, 5000, el.theta_sa, 2, 0.5, "K/W")
                    sa.setSpecialValueText("no heatsink")
                    sa.setToolTip("Resistance from a heatsink on top of the package to ambient, K/W (datasheet θSA). 0 = all power to the board. Needs θ junction-pad; steady state only.")
                    sa.valueChanged.connect(lambda v: self.doc.set_props(kind, i, theta_sa=v))
                    lay.addRow("Heatsink θSA", sa)
                    top_active = el.theta_sa > 0                                # The boxes of the top path appear as soon as there is a heatsink resistance
                    if top_active and el.theta <= 0:
                        need = QLabel("The top path also needs a junction-to-pad θ above zero (Junction box).")
                        need.setWordWrap(True)
                        th.hint(need)
                        need.setToolTip("The heat that goes up is split from the board heat, which needs θ junction-pad.")
                        lay.addRow(need)
                    why = ""
                    if top_active:                                              # The top path boxes appear as soon as there is a heatsink θSA
                        lay = box("Package top: junction to case", why)
                        jc = _spin(0, 5000, el.theta_jc_top, 2, 0.5, "K/W")
                        jc.setToolTip("Junction-to-case (top) θJC(top), K/W, in series with interface and heatsink. Used only with θSA.")
                        jc.valueChanged.connect(lambda v: self.doc.set_props(kind, i, theta_jc_top=v))
                        lay.addRow("θJC top", jc)
                        body_t = _spin(0, 50, 0.0, 2, 0.1, "mm")
                        body_t.setSpecialValueText("not used")
                        body_m = QComboBox()
                        for label, k_ in (("Mould compound (0.9 W/mK)", 0.9), ("Thermally enhanced mould (2.3 W/mK)", 2.3), ("Alumina ceramic (24 W/mK)", 24.0),
                                          ("Copper lid / heat spreader (385 W/mK)", 385.0)):
                            body_m.addItem(label, k_)
                        body_t.setToolTip("Estimate θJC(top) without a datasheet value: body thickness above the die, mm (QFN mould 0.3 to 1). θ = t / (k × area), an upper bound. 0 = not used.")
                        body_m.setToolTip("Body material above the die, W/mK: mould 0.9, enhanced mould 2.3 to 6, alumina 24, copper 385.")

                        def from_body(_v, t=body_t, m=body_m, spin=jc, e=el):
                            area = (e.contact_area or e.area())
                            if t.value() > 0 and area > 0:
                                spin.setValue(t.value() * 1e-3 / (m.currentData() * area))

                        body_t.valueChanged.connect(from_body)
                        body_m.currentIndexChanged.connect(from_body)
                        lay.addRow("Body thickness", body_t)
                        lay.addRow("Body material", body_m)
                        ca = _spin(0, 100000, el.contact_area * 1e6, 2, 5, "mm²")
                        ca.setSpecialValueText("the footprint")
                        ca.setToolTip("Area of the package top that touches the heatsink, mm² (0 = footprint; a lid or exposed die). Divides the interface resistance.")
                        ca.valueChanged.connect(lambda v: self.doc.set_props(kind, i, contact_area=v * 1e-6))
                        lay.addRow("Contact area", ca)
                        pad_form = box("Interface: package top to heatsink", why)
                        self._pad_rows(pad_form, kind, i, el, heater=True)
            elif kind == "heatsink":
                is_block = el.is_block()
                mode = QComboBox()
                mode.addItem("Manual input: I give h or θSA", False)
                mode.addItem("Metal block: the program computes it", True)
                mode.setCurrentIndex(1 if is_block else 0)
                mode.setToolTip("Manual input: an extra h or a datasheet θSA. Metal block: plate, metal, interface and fins; the program computes the spreading and the loss.")

                def switch(_i, m=mode):
                    block = bool(m.currentData())
                    if block != is_block:
                        # The extra h of a manual heatsink is its own coolant coefficient: carried into a block it would add cooling to the exposed surface that
                        # nobody asked for, so a new block starts at 0 and a heatsink going back to manual input gets the default again
                        self.doc.set_props(kind, i, **self._block_defaults(), merge=False) if block else self.doc.set_props(kind, i, thickness=0.0, h_extra=defaults.value("new_elements", "heatsink_h_extra"), merge=False)

                mode.currentIndexChanged.connect(switch)
                root.addRow("Cooling model", mode)                 # A single field: no box of its own
                area_m2 = float(polygon_area(np.asarray(el.polygon)))
                if not is_block:
                    lay = box("Manual input")
                    # One value is typed and the other follows (h = 1 / (θSA × area)); which one is typed is a choice of the form, kept while the heatsink is selected
                    use_rsa = self._manual_as.get((kind, i), "h") == "rsa"
                    how = QComboBox()
                    how.addItem("Heat transfer coefficient h (W/m²K)", "h")
                    how.addItem("Heatsink resistance θSA (K/W)", "rsa")
                    how.setCurrentIndex(1 if use_rsa else 0)
                    how.setToolTip("Type h (extra W/m²K on the face in the polygon) or θSA (K/W, converted to h = 1/(θSA × polygon area)).")

                    def pick_how(_i, c=how):
                        self._manual_as[(kind, i)] = c.currentData()
                        self.rebuild()

                    how.currentIndexChanged.connect(pick_how)
                    lay.addRow("Input as", how)
                    if use_rsa:
                        rsa = _spin(0, 5000, (1.0 / (el.h_extra * area_m2)) if el.h_extra > 0 and area_m2 > 0 else 0.0, 3, 0.1, "K/W")
                        rsa.setToolTip("Heatsink resistance to ambient θSA, K/W, at your air flow and mounting (0 = not used); spread over the polygon as h = 1/(θSA × area).")

                        def from_rsa(v, a=area_m2):
                            if a > 0:
                                self.doc.set_props(kind, i, h_extra=(1.0 / (v * a)) if v > 0 else 0.0)

                        rsa.valueChanged.connect(from_rsa)
                        lay.addRow("θSA from datasheet", rsa)
                        note = QLabel(f"Equivalent h = {el.h_extra:.1f} W/m²K over {area_m2 * 1e6:.0f} mm²")
                        note.setToolTip("The h the models use, from θSA and the polygon area.")
                        lay.addRow("", note)
                    else:
                        w = _spin(0, 5000, el.h_extra, 1, 5, "W/m²K")
                        w.valueChanged.connect(lambda v: self.doc.set_props(kind, i, h_extra=v))
                        w.setToolTip("Extra heat transfer coefficient on the face inside the polygon, W/m²K (the heatsink's convection plus radiation).")
                        lay.addRow("Extra h", w)
                        if el.h_extra > 0 and area_m2 > 0:
                            note = QLabel(f"Equivalent θSA = {1.0 / (el.h_extra * area_m2):.2f} K/W over {area_m2 * 1e6:.0f} mm²")
                            note.setToolTip("The θSA this h and the polygon area correspond to.")
                            lay.addRow("", note)
                else:
                    lay = box("Metal block")
                    only = QLabel("The FVM, FDM and 3D solid model the block fully. The LPTN and Analytic models have it in steady state only (Analytic within about 5 % of the FVM; LPTN up to about 7 % too cool with several pads or a small block); their time simulation does not.")
                    only.setWordWrap(True)
                    th.hint(only)
                    only.setToolTip("LPTN: one more ring-network layer, within about 5 % of the FVM with one pad, up to about 7 % too cool with several pads or a block much smaller than the board. Analytic: a tile graph, within about 5 %. No time simulation.")
                    lay.addRow(only)
                    block_t = _spin(0.01, 100, el.thickness * 1000, 2, 0.5, "mm")
                    block_t.setToolTip("Thickness of the metal block, mm. Heat enters only where it overlaps copper of this layer.")
                    block_t.valueChanged.connect(lambda v: self.doc.set_props(kind, i, thickness=v / 1000))
                    lay.addRow("Block thickness", block_t)
                    mat = QComboBox()
                    presets = list(METALS) + [("Custom", None, None)]
                    for label, k_, c_ in presets:
                        mat.addItem(label, (k_, c_))
                    cur = next((n for n, (_, k_, c_) in enumerate(presets) if k_ == el.k and c_ == el.rho_cp), len(presets) - 1)
                    mat.setCurrentIndex(cur)
                    kk = _spin(0.1, 1000, el.k, 1, 5, "W/mK")
                    kk.valueChanged.connect(lambda v: self.doc.set_props(kind, i, k=v))

                    def pick(_idx, mat=mat, kk=kk):
                        k_, c_ = mat.currentData()
                        if k_ is not None:
                            kk.setValue(k_)
                            self.doc.set_props(kind, i, k=k_, rho_cp=c_, merge=False)

                    mat.currentIndexChanged.connect(pick)
                    lay.addRow("Block material", mat)
                    lay.addRow("Block k", kk)
                    self._pad_rows(box("Interface: board to block"), kind, i, el, heater=False)
                    lay = box("Fins (optional)")
                    fh = _spin(0, 200, el.fin_height * 1000, 2, 1, "mm")
                    ft = _spin(0, 20, el.fin_thickness * 1000, 2, 0.1, "mm")
                    fp = _spin(0, 100, el.fin_pitch * 1000, 2, 0.5, "mm")
                    fh.setToolTip("Height of the plate fins, mm (0 = plain plate); area gain and efficiency tanh(mL)/(mL) applied.")
                    ft.setToolTip("Thickness of one fin, mm.")
                    fp.setToolTip("Distance between the axes of two fins, mm. A narrow gap chokes still-air convection (warned, not modelled).")
                    for key, spin in (("fin_height", fh), ("fin_thickness", ft), ("fin_pitch", fp)):
                        spin.valueChanged.connect(lambda v, k=key: self.doc.set_props(kind, i, **{k: v / 1000.0}))
                    lay.addRow("Fin height", fh)
                    lay.addRow("Fin thickness", ft)
                    lay.addRow("Fin pitch", fp)
                    lay = box("Extra cooling of the exposed surface (optional)")
                    w = _spin(0, 5000, el.h_extra, 1, 5, "W/m²K")
                    w.valueChanged.connect(lambda v: self.doc.set_props(kind, i, h_extra=v))
                    w.setToolTip("Added to h of the block's exposed surface and side walls, W/m²K (0 = board face h). For a finned block known from its datasheet.")
                    lay.addRow("Extra h", w)
            else:
                lay = box("Position, size and fill")                # The title above already says Via
                x = _spin(0, 2000, el.x * 1000, 2, 0.5, "mm")
                y = _spin(0, 2000, el.y * 1000, 2, 0.5, "mm")
                d = _spin(0.05, 5, el.diameter * 1000, 2, 0.05, "mm")
                fill = QComboBox()
                for name_, _k, _note in VIA_FILLS:
                    fill.addItem(name_)
                names = [e[0] for e in VIA_FILLS]
                if el.fill in names:
                    current = names.index(el.fill)
                elif el.filled:                                          # A file written before the fills had names: a copper-filled via
                    current = next((n for n, e in enumerate(VIA_FILLS) if e[1] >= 300.0), 0)
                else:
                    current = next((n for n, e in enumerate(VIA_FILLS) if abs(e[1] - el.fill_k) < 1e-9), None)
                    if current is None:
                        fill.addItem("Custom")
                        current = fill.count() - 1
                fill.setCurrentIndex(current)
                fill.setToolTip("Barrel fill; sets its typical k below (library in Preferences). A usual 'filled via' is epoxy, barely conducting; only plated copper is a heat path.")
                fill_k = _spin(0, 500, el.fill_k if not (el.filled and not el.fill_k) else 385.0, 2, 1, "W/mK")
                fill_k.setToolTip("Conductivity of the fill of this via, W/mK (typical value of the fill, editable; 0 = open).")
                typical = QLabel("")
                typical.setWordWrap(True)
                th.hint(typical)
                typical.setToolTip("Typical k and note of the fill, from the library.")
                entry = VIA_FILLS[current] if current < len(VIA_FILLS) else None
                typical.setText(f"Typical: {num(entry[1])} W/mK. {entry[2]}" if entry else "Custom value.")
                x.valueChanged.connect(lambda v: self.doc.set_props(kind, i, x=v / 1000))
                y.valueChanged.connect(lambda v: self.doc.set_props(kind, i, y=v / 1000))
                d.valueChanged.connect(lambda v: self.doc.set_props(kind, i, diameter=v / 1000))

                def pick_fill(idx):
                    if idx < len(VIA_FILLS):                              # The typical value of the library goes into this via
                        self.doc.set_props(kind, i, filled=False, fill_k=VIA_FILLS[idx][1], fill=VIA_FILLS[idx][0], merge=False)

                def edit_k(v):
                    # An edited value stays with this via; the name is kept as the family it started from
                    self.doc.set_props(kind, i, filled=False, fill_k=v, merge=True)

                fill.currentIndexChanged.connect(pick_fill)
                fill_k.valueChanged.connect(edit_k)
                lay.addRow("X", x)
                lay.addRow("Y", y)
                lay.addRow("Drill diameter", d)
                lay.addRow("Fill", fill)
                lay.addRow("Fill conductivity", fill_k)
                lay.addRow(typical)
            if kind != "via":
                self._geometry_rows(box("Position and size"), kind, i, el)
        # 12 characters, not 14: with the 'Interface conductivity' label column a 14-character list made a heat source or a heatsink need 334 to 337 px, a
        # horizontal scroll bar in the 340 px dock (the open list still shows every entry in full)
        compact_combos(self.form_host, chars=12)
        tips.apply(self.form_host)
        a11y.name_fields(self.form_host)                       # Screen readers read the label of each field, not only its value
        self._form_selection = list(self.selection)
        # Show the new form now and lay it out: a widget put in a layout is shown by a queued call, so for one event cycle the form counted as
        # empty and the scroll area of the dock kept the old height; the rows of a taller form were drawn on top of each other (README screenshots)
        self.form_host.show()
        self.form_host.layout().activate()
        self.lay.activate()
        a11y.chain_after(self, self._focus_chain())            # Tab goes through the new fields right after the dock, not after the tool bar
        if focus_at is not None:
            chain = self._focus_chain()
            if focus_at < len(chain):
                chain[focus_at].setFocus(Qt.TabFocusReason)          # Tab focus also selects the text of a number, ready to be typed over
        self._updating = False

    def _focus_chain(self):
        """!
        @brief The fields of the form that take the keyboard focus, in the order they were created (the same order for the same element).
        @return List of QWidget.
        """
        out = []
        for w in self.form_host.findChildren(QWidget):
            parent = w.parentWidget()
            if isinstance(parent, (QAbstractSpinBox, QComboBox)):     # The line edit inside a number or a list belongs to it
                continue
            if w.focusPolicy() & Qt.TabFocus and w.isEnabled() and w.isVisibleTo(self.form_host):
                out.append(w)
        return out

    def _focus_position(self):
        """!
        @brief Position in the focus chain of the field that has the keyboard focus.
        @return Index, or None when the focus is outside the form.
        """
        w = QApplication.focusWidget()
        if w is None or not self.form_host.isAncestorOf(w):
            return None
        chain = self._focus_chain()
        while w is not None and w not in chain:
            w = w.parentWidget()
        return chain.index(w) if w is not None else None

    @staticmethod
    def _block_defaults():
        """!
        @brief Properties of a new metal block from the user's defaults: thickness, metal and interface material.
        @return Dict of Heatsink fields (the extra h starts at 0).
        """
        new = defaults.load()["new_elements"]
        metal = next((m for m in METALS if m[0] == new["block_metal"]), METALS[0])
        pad = next((i for i in INTERFACES if i[0] == new["block_interface"]), None)
        out = dict(thickness=new["block_thickness_mm"] * 1e-3, h_extra=0.0, k=metal[1], rho_cp=metal[2])
        if pad is not None:
            out.update(pad_thickness=pad[2] * 1e-3, pad_k=pad[1], contact_r=pad[2] * 1e-3 / pad[1])
        return out

    def _pad_rows(self, lay, kind, index, el, heater, base=False):
        """!
        @brief The interface between a heatsink and the board or the package: one dielectric sheet (paste, gap pad) with its own material and thickness.
        @details Rows: a material preset (typical thickness and conductivity), the thickness (mm), the conductivity (W/mK) and the resulting resistance per area
                 (K cm2/W). The sheet defines the resistance as thickness / conductivity; typing the resistance directly replaces the sheet (custom value).
        @param lay Form layout.
        @param kind Element kind ("heater" or "heatsink").
        @param index Element index.
        @param el The element (a Heater for the package top, a Heatsink for a block on the board).
        @param heater True for the interface of a part, False for the interface under a metal block.
        @param base True for the interface UNDER a pure heat source (between it and the board); False for the one on top of the package.
        """
        where = "between the heater and the board" if base else ("between the package top and the heatsink" if heater else "between the board and the block")
        r_now = el.base_interface_kcm2() if base else (el.interface_kcm2() if heater else el.interface_resistance() * 1e4)
        t_now, k_now = (el.base_pad_thickness, el.base_pad_k) if base else (el.pad_thickness, el.pad_k)

        def write(thickness, conductivity, resistance):
            # Resistance in K cm2/W; the sheet fields are zero for a typed resistance
            if base:
                fields = dict(base_pad_thickness=thickness, base_pad_k=conductivity, base_interface=resistance)
            else:
                fields = dict(pad_thickness=thickness, pad_k=conductivity)
                fields.update(interface=resistance) if heater else fields.update(contact_r=resistance * 1e-4)
            self.doc.set_props(kind, index, merge=False, **fields)

        mat = QComboBox()
        mat.addItem("Interface material preset…", None)
        mat.addItem("Direct contact (no material, R = 0)", "direct")
        for label, k_, t_ in INTERFACES:
            mat.addItem(f"{label}: {num(t_)} mm", (k_, t_ * 1e-3))
        mat.setToolTip(f"The sheet {where} (paste or gap pad): a preset fills its thickness and k (indicative, apparent). "
                       "'Direct contact': no material, R = 0 (optimistic).")
        sheet_t = _spin(0, 20, t_now * 1000, 3, 0.1, "mm")
        sheet_t.setToolTip(f"Thickness of the sheet {where}, mm (paste 0.05 to 0.1, gap pad 0.5 to 1.5); R = t / k. 0 = type R below.")
        kk = _spin(0, 100, k_now, 2, 0.5, "W/mK")
        kk.setToolTip("Apparent conductivity of the sheet, W/mK (grease 1 to 5, gap pads 1 to 6; below the datasheet's bulk value).")
        res = _spin(0, 1000, r_now, 3, 0.1, "K·cm²/W")
        res.setToolTip(f"Resistance per area of the interface {where}, K·cm²/W: t / k of the sheet, or typed (replaces it). Paste 0.3 to 0.5, gap pad 1.7 to 10; 0 = perfect. " +
                       ("Divided by the contact area." if heater else "Over the copper under the block."))

        def pick(_i):
            data = mat.currentData()
            if data == "direct":
                write(0.0, 0.0, 0.0)                                   # No sheet and no resistance: perfect contact (optimistic)
            elif data is not None:
                k_, t_ = data
                write(t_, k_, t_ / k_ * 1e4)

        def sheet(_v):
            if sheet_t.value() > 0 and kk.value() > 0:
                write(sheet_t.value() * 1e-3, kk.value(), sheet_t.value() * 1e-3 / kk.value() * 1e4)

        mat.currentIndexChanged.connect(pick)
        sheet_t.valueChanged.connect(sheet)
        kk.valueChanged.connect(sheet)
        res.valueChanged.connect(lambda v: write(0.0, 0.0, v))
        lay.addRow("Interface material", mat)
        lay.addRow("Interface thickness", sheet_t)
        lay.addRow("Interface conductivity", kk)
        lay.addRow("Interface resistance", res)

    def _layer_combo(self, current, outer_only=False, cb=None):
        """!
        @brief Layer chooser.
        @param current Current 0-based layer or None.
        @param outer_only If True offer only the top and bottom layers (heatsinks).
        @param cb Callable(index) connected to the selection.
        @return QComboBox whose item data holds the 0-based layer.
        """
        n = self.doc.problem.board.layers
        combo = QComboBox()
        layers = [0, n - 1] if outer_only and n > 1 else ([0] if outer_only else list(range(n)))
        if current is None:
            combo.addItem("choose…", -1)
        for l in layers:
            combo.addItem(f"{l + 1}" + (" (top)" if l == 0 else " (bottom)" if l == n - 1 else ""), l)
        if current is not None:
            combo.setCurrentIndex(max(combo.findData(current), 0))
        if cb:
            combo.currentIndexChanged.connect(lambda _i: cb(combo.currentData()))
        return combo

    def _set_layers(self, items, layer):
        """!
        @brief Move elements to a layer.
        @param items List of (kind, index).
        @param layer 0-based layer or -1 for "no change".
        """
        if self._updating or layer is None or layer < 0:
            return

        def mutate(proj):
            for kind, i in items:
                getattr(proj.problem, {"zone": "zones", "heater": "heaters", "heatsink": "heatsinks"}[kind])[i].layer = layer

        self.doc.edit("Change layer", mutate)

    def _geometry_rows(self, lay, kind, i, el):
        """!
        @brief Position and size of a selected shape: editable rows for a rectangle (plus its area), a read-only summary (vertices, box, area) for any other polygon.
        @param lay Form layout.
        @param kind Element kind.
        @param i Element index.
        @param el The element.
        """
        p = np.asarray(el.polygon) * 1000.0
        x0, y0 = p[:, 0].min(), p[:, 1].min()
        w, h = p[:, 0].max() - x0, p[:, 1].max() - y0
        area = float(polygon_area(np.asarray(el.polygon))) * 1e6
        if not _is_rect(p):
            info = QLabel(f"Polygon with {len(p)} vertices (drag the corner handles to reshape): box {w:.2f} × {h:.2f} mm at ({x0:.2f}, {y0:.2f}), area {area:.2f} mm²")
            info.setWordWrap(True)
            info.setToolTip("Measures of the shape, mm from the board's lower-left corner.")
            lay.addRow(info)
            return
        fields = {"x": _spin(-1000, 2000, x0, 2, 0.5, "mm"), "y": _spin(-1000, 2000, y0, 2, 0.5, "mm"),
                  "w": _spin(0.1, 2000, w, 2, 0.5, "mm"), "h": _spin(0.1, 2000, h, 2, 0.5, "mm")}
        tips = {"x": "X of the left edge, mm from the board's lower-left corner.", "y": "Y of the lower edge, mm from the board's lower-left corner.",
                "w": "Width of the rectangle along x, mm.", "h": "Height of the rectangle along y, mm."}

        def commit():
            x, y, ww, hh = (fields[k].value() for k in "xywh")
            self.doc.edit("Edit shape", lambda proj: setattr(
                getattr(proj.problem, {"zone": "zones", "heater": "heaters", "heatsink": "heatsinks"}[kind])[i],
                "polygon", np.array([[x, y], [x + ww, y], [x + ww, y + hh], [x, y + hh]]) / 1000.0),
                merge_key=f"geom{kind}{i}")

        for label, key in (("X", "x"), ("Y", "y"), ("Width", "w"), ("Height", "h")):
            fields[key].setToolTip(tips[key])
            fields[key].valueChanged.connect(lambda _v: commit())
            lay.addRow(label, fields[key])
        info = QLabel(f"Area {area:.2f} mm²")
        info.setToolTip("Area of the rectangle, mm².")
        lay.addRow("", info)


class WarningList(QTextBrowser):
    """!
    @brief The input warnings of the design as a compact clickable list under the Run button.

    @details Hidden when there is no warning; a single warning takes only the height of its text; several warnings
    are listed one per paragraph under a count, up to a maximum height, with a scroll bar beyond it. Clicking a
    warning that is about an element emits warning_clicked with the kind and the index of that element.
    """

    warning_clicked = Signal(str, int)
    TIP = ("Input warnings; the calculation still runs. Click one to select its element; hover for the full text (also in the Results summary).")
    MAX_HEIGHT = 150                                  # Pixels; more warnings than fit scroll
    MIN_HEIGHT = 40                                   # Pixels; a low window squeezes the list down to about two lines, never below

    def __init__(self, parent=None):
        """!
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.setOpenLinks(False)
        self.setFrameShape(QTextBrowser.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.anchorClicked.connect(self._clicked)
        self.warnings = []
        self.stale = False                            # True between an edit and the next check: the list may name elements that moved or went
        self.max_height = self.MAX_HEIGHT
        self.setToolTip(self.TIP)
        self.setVisible(False)

    def set_warnings(self, warnings):
        """!
        @brief Show a list of warnings.
        @param warnings List of warning strings; those with attributes kind and index (checks.CheckWarning) are clickable.
        """
        self.warnings = list(warnings)
        self.stale = False
        self.setToolTip(self.TIP)
        if not self.warnings:
            self.setHtml("")
            self.setVisible(False)
            return
        parts = []
        tone = th.colors(th.current_name())["alert"]      # One token for the text, the link and the symbol of every entry
        if len(self.warnings) > 1:
            parts.append(f"<p style='color:{tone}'><b>⚠ {len(self.warnings)} warnings</b> (click one to select its element)</p>")
        for w in self.warnings:
            text = html.escape(line(w))                   # The one-line form; the full measured text is the tooltip of the item (viewportEvent)
            kind, index = getattr(w, "kind", None), getattr(w, "index", None)
            if kind is not None and index is not None:
                text = f'<a href="{kind}:{index}" style="color:{tone}; text-decoration:none">{text}</a>'
            parts.append(f"<p style='color:{tone}'>⚠ {text}</p>" if len(self.warnings) == 1
                         else f"<p style='margin-top:2px; color:{tone}'>• {text}</p>")
        self.setHtml("".join(parts))
        self.setVisible(True)
        self._fit()

    def changeEvent(self, event):
        """!
        @brief Rebuild the text when the palette changes (theme switch): the link colour is fixed when the HTML is set.
        @param event QEvent.
        """
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange and self.warnings and not getattr(self, "_rebuilding", False):
            self._rebuilding, stale = True, self.stale
            try:
                self.set_warnings(self.warnings)
                if stale:
                    self.set_stale()
            finally:
                self._rebuilding = False

    def viewportEvent(self, event):
        """!
        @brief Show the full text of the warning under the mouse as a tooltip (the list shows the one-line form).
        @param event The Qt event.
        @return bool True when the event was handled.
        """
        if event.type() == QEvent.ToolTip and self.warnings and not self.stale:
            block = self.cursorForPosition(event.pos()).blockNumber() - (1 if len(self.warnings) > 1 else 0)    # Block 0 is the count when there are several
            if 0 <= block < len(self.warnings):
                # The text names elements of the project (heater, zone and part names, imported designators): Qt reads a tooltip that looks like markup as
                # rich text, so it is escaped and its wrapped lines kept, and a name such as <img src=...> is shown as typed
                wrapped = "\n".join(textwrap.wrap(str(self.warnings[block]), 90))
                QToolTip.showText(event.globalPos(), "<p style='white-space:pre'>" + html.escape(wrapped) + "</p>", self)
                return True
        return super().viewportEvent(event)

    def recolour(self):
        """!
        @brief Draw the same warnings again after a change of theme: Qt gives a link its colour from the palette when the HTML is read, not when it is painted.
        """
        stale = self.stale
        self.set_warnings(self.warnings)
        if stale:
            self.set_stale()

    def set_stale(self):
        """!
        @brief Mark the list as out of date (the design was edited and not yet checked): its links stop selecting elements.
        """
        if self.warnings and not self.stale:
            self.stale = True
            self.setToolTip("Input warnings: the design was edited; the list refreshes in a moment.")

    def set_max_height(self, height):
        """!
        @brief Limit the height of the list (a low window keeps room for the Run button).
        @param height Maximum height in pixels; at least 40.
        """
        height = max(self.MIN_HEIGHT, min(int(height), self.MAX_HEIGHT))
        if height != self.max_height:
            self.max_height = height
            if self.warnings:
                self._fit()

    def _fit(self):
        """!
        @brief Let the height follow the wrapped text, up to the maximum, and let a low dock squeeze it down to MIN_HEIGHT.
        """
        self.document().setTextWidth(max(self.viewport().width(), 100))
        h = int(self.document().size().height()) + 6
        # Not a fixed height: a fixed height is a minimum too, and the list then raised the minimum height of the whole
        # window (30 warnings forced a window asked for 420 px to 559 px); the list shrinks first and scrolls
        self.setMinimumHeight(min(h, self.MIN_HEIGHT))
        self.setMaximumHeight(min(h, self.max_height))

    def sizeHint(self):
        """!
        @brief Preferred size: the height of the wrapped text up to the maximum, so that a tall dock shows the whole list.
        @return QSize.
        """
        s = super().sizeHint()
        s.setHeight(self.maximumHeight() if self.warnings else 0)
        return s

    def resizeEvent(self, event):
        """!
        @brief Re-wrap the text for the new width.
        @param event Qt resize event.
        """
        super().resizeEvent(event)
        if self.warnings:
            self._fit()

    def _clicked(self, url):
        """!
        @brief Report the element of a clicked warning.
        @param url Link of the clicked warning, "kind:index".
        """
        if self.stale:                                # Its element numbers may belong to another element now
            return
        kind, _, index = url.toString().partition(":")
        if index.isdigit():
            self.warning_clicked.emit(kind, int(index))


class SolverPanel(QWidget):
    """!
    @brief Model choice, solver settings and the Run button.
    """

    run_requested = Signal()
    cancel_requested = Signal()
    status_changed = Signal(str)                           # The line under the Run button changed (the main window mirrors it in the status bar)
    RUN_TEXT = "Run simulation   (F5)"
    STOP_TEXT = "Stop   (Ctrl+.)"
    STOP_TIP = "Stop the calculation (Ctrl+.)"

    def __init__(self, doc, parent=None):
        """!
        @param doc The Document.
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.doc, self._updating = doc, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        g = CollapsibleBox("Models", "simulation")
        v = QVBoxLayout(g.body)
        # The names come from the one table of the core (results.MODEL_FULL); the FVM adds its role, which the program really gives it (the column 'Error vs FVM')
        self.cb = {k: QCheckBox(model_full_label(k) + (", reference" if k == "fvm" else "")) for k in ("fvm", "lumped", "analytic", "fdm", "solid3d", "fem")}
        off = "Off by default; a cross-check of the three models above. "
        tips = {"fvm": "Reference model: any geometry, exact energy balance. Use it for final answers and when a warning appears. Cost grows with the cells. Against the finite elements "
                       "(hottest column, 14 plain boards): 0.60 % mean, 1.4 % largest at a 1 mm cell, 0.15 and 0.46 % at 0.5 mm (10 of them); the hottest column of a drawn L corner does not converge "
                       "in the cell (6 to 36 % below the converged value).",
                "lumped": "Fast network (milliseconds). Against the finite elements (hottest column, 1 mm cell): +0.9 to +4.6 % on nine plain boards, 7 to 11 % low on a part over a copper "
                          "window with bare laminate round it, 10 and 31 % low on two outlines (warned). Weak where a copper edge crosses a heater and for thin heaters.",
                "analytic": "Closed-form series (instant). Against the finite elements (hottest column, 1 mm cell): -0.5 to +1.2 % on nine plain boards, 31 to 54 % low on a part "
                            "over a copper window with bare laminate round it (warned). Unreliable where a copper edge crosses a heater.",
                "solid3d": off + "The board as a real 3D solid (slabs for every layer and gap; copper above 105 µm as several). Steady state only; slower and larger (example board: 15 s, 3.5 GB). "
                           "Skipped above the memory limit. Against the finite elements (hottest column, 14 plain boards): 0.93 % mean, 2.2 % largest above at a 1 mm cell, 0.30 and 0.77 % at 0.5 mm (8 of them); "
                           "4.5 to 4.8 % above on a copper window at 1 mm.",
                "fdm": off + "Node-centred finite differences of the same model (steady, animation, profiles). Against the finite elements (hottest column, 14 plain boards): 0.62 % mean, "
                           "2.4 % largest at a 1 mm cell, 0.21 and 0.51 % at 0.5 mm (10 of them).",
                # (at most eight full stops, decimals included: the details are in the guide, tests/test_fem_gui.py)
                "fem": off + "The board as a 3D solid of finite elements (hexahedra through every copper layer and gap): steady state, animation and power profiles. On plain boards "
                       "it reads between 0.3 % above and 1.4 % below the FVM at a 1 mm cell (14 plain boards; mostly the finite volumes' own error); thick copper has its surface resolved, a metal block is "
                       "its mean (no surface). In time it is the one to believe from about 0.3 s after a power step (the other models carry one node per layer) and it never "
                       "decides the profile regime; slower than the 3D solid, a time run can be refused for its size, and a large mesh is left out above the memory limit or "
                       "when it needs the package pyamg."}
        for k, c in self.cb.items():
            c.setToolTip(tips[k])
            c.toggled.connect(self._apply)
            if k == "fdm":
                # A thin line (the muted tone, set in _update_availability so that it follows a theme switch) separates the three main models from the three
                # that are off by default and cross-check them
                self._separator = QFrame()
                self._separator.setFixedHeight(1)
                v.addWidget(self._separator)
            v.addWidget(c)
        lay.addWidget(g)
        lay.addSpacing(6)                                  # With the 4 px under the Models box and the 4 px above the Settings body: 10 px around the Settings toggle

        g = CollapsibleBox("Settings", "simulation")
        self.cell = _spin(0.1, 20, 1.0, 2, 0.25, "mm")
        self.auto_cell = QPushButton("Auto")
        self.auto_cell.clicked.connect(self._auto_cell)
        cell_row = QHBoxLayout()
        cell_row.addWidget(self.cell, 1)
        cell_row.addWidget(self.auto_cell)
        self.cells_label = QLabel()
        self.cells_label.setWordWrap(True)                 # With the 3D solid selected the count and its note are long
        self.cells_label.setTextFormat(Qt.RichText)        # The verdict of each model is coloured
        th.hint(self.cells_label)                          # Smaller text in the hint colour (11 px; 5.3:1 light, 6.3:1 dark); the verdict spans keep their colour
        self.cells_label.setToolTip("Unknowns and estimated memory of each model against the limit (Preferences). Green: fits; amber: slow; red: will not run, use the cell shown.")
        self._running = False                              # True while a calculation runs
        self._busy = False                                 # True while any calculation runs or waits: the Run button is then the Stop button
        self._hold = False                                 # True for a double-click interval after a Stop: Run is shown but not yet clickable
        self.blocked = ""                                  # Why Run is disabled (a model above the memory limit), "" when it is not
        self.solver = QComboBox()
        self.solver.addItem("Sparse direct (exact)", "direct")
        self.solver.addItem("Conjugate gradients", "cg")
        self.solver.addItem("SOR (iterative, for comparison)", "sor")
        self.rings = QSpinBox()
        self.rings.setRange(3, 40)
        self.modes = QSpinBox()
        self.modes.setRange(20, 800)
        self.modes.setSingleStep(20)
        self.local = QCheckBox("Local via and heatsink corrections")
        self.hot = _spin(-50, 1000, 100, 1, 5, "°C")
        self.lam_s = _spin(0.05, 5.0, 0.4, 2, 0.05, "mm")
        self.lam_n = QSpinBox()
        self.lam_n.setRange(1, 16)
        self.lam_n.setValue(4)
        self.fem_gap = QSpinBox()
        self.fem_gap.setRange(2, 24)
        self.fem_gap.setValue(6)
        self.fem_ref = _spin(1, 4, 2.0, 1, 0.5, "")
        self.fem_gap.setToolTip("FEM: elements across every dielectric gap (2 to 24, default 6). Six or twelve give the same temperature to 0.1 mK; each one adds unknowns, "
                                "so memory and time.")
        self.fem_ref.setToolTip("FEM: ratio of the cell to the fine element near the parts and via patches (1 to 4, default 2). 1 = no refinement. The default is enough: "
                                "1 to 4 moves a peak by less than 0.01 K; a larger ratio adds unknowns.")
        self.lam_s.setToolTip("Longest laminate sub-gap between copper nodes, mm (0.05 to 5, default 0.40), where copper is absent and along a cooled edge (FVM, FDM). "
                              "Smaller: closer to a 3D solid, slower.")
        self.lam_n.setToolTip("Most sub-gaps per laminate gap (1 to 16, default 4; 1 = off): min(this, d / sub-gap rounded up). Error falls as 1/n; each one costs memory. "
                              "More needs a smaller sub-gap too.")
        self.solver.setToolTip("Solver of the FVM system: sparse direct (exact, default), conjugate gradients, or SOR (comparison, slow).")
        self.rings.setToolTip("Rings of each heater's thermal network. Rings under one cell are merged: 10 is enough.")
        self.modes.setToolTip("Cosine modes per direction of the analytical series (more resolve smaller parts).")
        self.local.setToolTip("Apply vias and heatsinks locally in the analytical model (Green function) instead of smearing them. "
                              "Steady run only: the time run (power profiles) always treats vias and heatsinks locally.")
        self._build_groups(g, cell_row)
        lay.addWidget(g)

        self.run = QPushButton(self.RUN_TEXT)
        self.run.setObjectName("primary")
        self.run.clicked.connect(self._run_clicked)        # Run when idle, Stop while a calculation runs
        self.progress = QProgressBar()
        self.progress.setObjectName("runProgress")         # A slim bar (theme style): an empty full-height box was always shown under Run
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        keep = self.progress.sizePolicy()
        keep.setRetainSizeWhenHidden(True)                 # Hidden when idle, its place kept: the boxes below do not jump when a run starts
        self.progress.setSizePolicy(keep)
        self.progress.setVisible(False)
        # The status line: up to three lines, the rest elided with the whole text in the tooltip; it always keeps two lines of height so that a
        # one-line stage and a two-line one ('Solving FEM (assembly and solve: ...)') do not move the Models box while a calculation runs
        self.status = ElidedLabel("", max_lines=3)
        self.status.setMinimumHeight(2 * self.status.fontMetrics().lineSpacing() + 2)
        self.checks = WarningAccordion("simulation")          # The 'Warnings (N)' box of the scrolled settings
        # The Run button and the progress are a header of their own: the main window keeps it above the scrolled boxes, so the
        # main action stays in sight when the dock is short (at the default window size it had scrolled out of view)
        self.footer = QWidget()
        fl = QVBoxLayout(self.footer)
        fl.setContentsMargins(8, 4, 8, 8)
        fl.addWidget(self.run)
        fl.addWidget(self.progress)
        fl.addWidget(self.status)
        lay.addWidget(self.checks)
        lay.addStretch(1)

        for w in (self.cell, self.rings, self.modes, self.hot, self.lam_s, self.lam_n, self.fem_gap, self.fem_ref):
            w.valueChanged.connect(self._apply)
        self.solver.currentIndexChanged.connect(self._apply)
        self.local.toggled.connect(self._apply)
        # An undo or a redo restores the whole project, the options included, and emits only `changed`: the boxes are reloaded then too (refresh also updates the cell
        # counts and the greyed settings), or a box would show an option the document no longer has and, since only edited boxes are written, never correct it
        doc.changed.connect(self.refresh)
        doc.state_changed.connect(self.refresh)
        self._base_tips = {k: c.toolTip() for k, c in self.cb.items()}
        compact_combos(self)
        self.refresh()

    # The groups of the Settings box: (title, tag shown at the right, models served, rows). A row is (label text or None for a full-width row, attribute of the widget or layout).
    GROUPS = (("All models", "All", (), (("Cell size", "cell_row"), (None, "cells_label"), ("Hotspot limit", "hot"))),
              ("Finite volume (FVM)", "FVM", ("fvm",), (("FVM solver", "solver"),)),
              ("Laminate (FVM, FDM)", "FVM·FDM", ("fvm", "fdm"), (("Laminate sub-gap", "lam_s"), ("Laminate sub-gaps", "lam_n"))),
              ("Thermal network (LPTN)", "LPTN", ("lumped",), (("LPTN rings", "rings"),)),
              ("Analytical", "Analytic", ("analytic",), (("Analytic modes", "modes"), (None, "local"))),
              ("Finite elements (FEM)", "FEM", ("fem",), (("FEM gap elements", "fem_gap"), ("FEM refinement", "fem_ref"))))

    def _build_groups(self, box, cell_row):
        """!
        @brief Fill the Settings box: six groups, each a title with the models it serves and a hairline, then its rows, all in ONE grid.
        @details One grid means one label column and one field column for every group, so the labels start at one x and the fields at another, in every group. The
                 label column is as wide as the longest label plus 6 px. A group whose models are not ticked is greyed by `_update_availability`.
        @param box The Settings CollapsibleBox.
        @param cell_row The QHBoxLayout of the cell spin box and the Auto button.
        """
        self.cell_row = cell_row
        body = QVBoxLayout(box.body)
        body.setContentsMargins(0, 4, 0, 0)                # With the 6 px above the box: 10 px between the toggle and the first title (the box adds 2 below its header)
        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)
        self._heads, self._rows, self._grid_labels, self._grid_fields = [], {}, [], []
        label_w = max(QLabel().fontMetrics().horizontalAdvance(text) for _t, _g, _m, rows in self.GROUPS for text, _a in rows if text) + 6
        r = 0
        for gi, (title, tag, models, rows) in enumerate(self.GROUPS):
            head = QWidget()
            hl = QVBoxLayout(head)
            hl.setContentsMargins(0, 8 if gi else 0, 0, 0)
            hl.setSpacing(3)
            top = QHBoxLayout()
            top.setSpacing(6)
            t = QLabel(title)
            chip = QLabel(tag)
            top.addWidget(t)
            top.addStretch(1)
            top.addWidget(chip)
            line_ = QFrame()                               # A 1 px strip painted by its style sheet (an HLine frame drew nothing with a style sheet)
            line_.setFixedHeight(1)
            line_.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            hl.addLayout(top)
            hl.addWidget(line_)
            served = ", ".join(self.GROUP_TAGS.get(m, m) for m in models) if models else "every model"
            for w in (t, chip):
                w.setToolTip(f"Settings used by: {served}.")
            grid.addWidget(head, r, 0, 1, 2)
            self._heads.append({"title": t, "tag": chip, "line": line_, "tag_text": tag, "models": models})
            r += 1
            for text, attr in rows:
                item = getattr(self, attr)
                widgets = [item] if isinstance(item, QWidget) else [item.itemAt(k).widget() for k in range(item.count()) if item.itemAt(k).widget()]
                if text:
                    lab = QLabel(text)
                    lab.setFixedWidth(label_w)
                    lab.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    grid.addWidget(lab, r, 0)
                    grid.addLayout(item, r, 1) if isinstance(item, QHBoxLayout) else grid.addWidget(item, r, 1)
                    # tips.apply reads QFormLayout rows only: a grid row gets the tooltip of its label (on the label and on the field, unless the field has its own)
                    tip = tips.TIPS.get(text.lower(), "")
                    for w in [lab] + widgets:
                        if tip and not w.toolTip():
                            w.setToolTip(tip)
                    self._grid_labels.append(lab)
                    self._grid_fields.append(item)
                    for w in widgets:
                        self._rows[w] = lab
                else:
                    grid.addWidget(item, r, 0, 1, 2)       # Full width: in the field column the long text made the panel about 350 px wide
                r += 1

    GROUP_TAGS = {"fvm": "FVM", "fdm": "FDM", "lumped": "LPTN", "analytic": "Analytic", "fem": "FEM"}

    def _style_groups(self, on, blocked):
        """!
        @brief Colour the titles, tags and hairlines of the six groups for the current theme and grey the groups whose models are not ticked.
        @param on Function model key -> ticked.
        @param blocked True on a board with a metal block (the laminate rule does not apply there).
        """
        c = th.colors(th.current_name())
        # The title text takes accent_text (the accent reaches only 3.7:1 on the light window); the hairline keeps the accent (a line has no minimum contrast)
        for info in self._heads:
            ms = info["models"]
            active = (not ms) or (any(on(k) for k in ms) and not (ms == ("fvm", "fdm") and blocked))
            info["title"].setStyleSheet(f"color: {c['accent_text'] if active else c['muted']}; font-weight: 700;")
            # Not ticked is said in words too, never by colour alone
            info["tag"].setText(info["tag_text"] if active else f"{info['tag_text']} · not ticked")
            info["tag"].setStyleSheet(f"color: {c['hint'] if active else c['muted']}; font-size: 11px;")
            info["line"].setStyleSheet(f"background: {c['accent'] if active else c['border']}; border: none;")
        self._separator.setStyleSheet(f"background: {c['muted']}; border: none;")

    def _update_availability(self, *_):
        """!
        @brief Grey out the settings of the models that are not selected, and the titles of their groups.
        @param _ Ignored (extra arguments of the Qt signal).
        """
        on = lambda k: self.cb[k].isChecked()                                  # noqa: E731
        # The laminate rule is not applied to a board with a metal block (laminate.uses_rule), so its two numbers are greyed there too
        blocked = not laminate.uses_rule(self.doc.problem)
        lam_on = (on("fvm") or on("fdm")) and not blocked
        used = lambda who: f"used only by {who}, not selected or not available here."   # noqa: E731
        lam_why = "not used on a board with a metal block (the laminate rule does not apply there)." if blocked else used("the FVM or the FDM")
        for widget, active, why in ((self.solver, on("fvm"), used("the FVM")), (self.lam_s, lam_on, lam_why), (self.lam_n, lam_on, lam_why), (self.rings, on("lumped"), used("the LPTN model")),
                                    (self.modes, on("analytic"), used("the Analytic model")), (self.local, on("analytic"), used("the Analytic model")),
                                    (self.fem_gap, on("fem"), used("the FEM")), (self.fem_ref, on("fem"), used("the FEM"))):
            base = widget.property("base_tip")
            if base is None:                                                      # First time: remember the tooltip the control had
                base = widget.toolTip()
                widget.setProperty("base_tip", base)
            tip = base if active else (base + "\n\n" if base else "") + f"Greyed: {why}"
            widget.setEnabled(active)
            widget.setToolTip(tip)
            label = self._rows.get(widget)                                         # The label of the row greys and explains itself like its field
            if label is not None:
                label.setEnabled(active)
                label.setToolTip(tip)
        self._style_groups(on, blocked)

    def refresh(self):
        """!
        @brief Load the options from the document.
        """
        o = self.doc.options
        self._updating = True
        for k, c in self.cb.items():
            c.setChecked(k in o.models)
        self._shown = {}                                       # What each box shows now: _apply writes only the boxes whose value differs
        self._put(self.cell, o.cell_mm)
        self.solver.setCurrentIndex(max(self.solver.findData(o.linear_solver), 0))
        self._put(self.rings, o.lumped_rings)
        self._put(self.modes, o.analytic_modes)
        self.local.setChecked(o.analytic_local_corrections)
        self._put(self.hot, o.hotspot_c)
        self._put(self.lam_s, o.laminate_s_max_mm)
        self._put(self.lam_n, o.laminate_n_max)
        self._put(self.fem_gap, o.fem_gap_elements)
        self._put(self.fem_ref, o.fem_refine)
        self._updating = False
        self._update_cells()
        self._update_availability()

    def _put(self, widget, value):
        """!
        @brief Show a stored option in a box, widening the box if the value is outside its range, and remember what the box shows.
        @param widget The spin box.
        @param value The stored value, in the unit of the box.
        """
        show_value(widget, value)
        self._shown[widget] = widget.value()

    def verdicts(self):
        """!
        @brief The memory verdicts of the selected models that the guard estimates (FVM, FDM, 3D solid, FEM) at the current cell.
        @details The estimate starts from the cheap lower bound of the unknowns; the exact count (which samples the copper) is made only when the bound fits. The base
                 is that of the calculation process, where the solve runs.
        @return List of memory.Verdict.
        """
        models = tuple(k for k in GUARDED_MODELS if self.cb[k].isChecked())
        return memory.check(self.doc.problem, models, self.cell.value(), fraction=self.doc.options.memory_fraction, base=memory.BASE_DEFAULT, refuse="return",
                            quiet=True, laminate_params=self.doc.options.laminate_params(), fem_params=self.doc.options.fem_params())

    def _update_cells(self):
        """!
        @brief Show the unknowns and the memory verdict (ok, slow, refuse) of each selected model, and disable Run when a model would be refused.
        """
        rows, blocked = [], ""
        # Darker tones on a light window, lighter ones on a dark window (the theme's ok, warn and bad entries), each 4.5:1 or more on its window
        tone = th.colors(th.current_name())
        colours = {"ok": tone["ok"], "slow": tone["warn"], "refuse": tone["bad"]}
        names = {"fvm": "FVM", "fdm": "FDM", "solid3d": "3D solid", "fem": "FEM"}
        try:
            verdicts = self.verdicts()
        except ValueError as exc:
            # A project that cannot be counted (imported copper whose masks no longer fit the board size) must not raise inside a Qt slot: say it and block Run
            msg = str(exc)
            self.cells_label.setText(f'<span style="color:{colours["refuse"]}">{html.escape(msg)}</span>')
            self.cells_label.setVisible(True)
            self.blocked = msg
            self._style_run_button()
            return
        for v in verdicts:
            gb = f"{v.estimate / memory.GB:.1f} of {v.limit / memory.GB:.1f} GB"
            least = "" if v.exact else "≥ "
            text = f"{names[v.model]}: {least}{v.unknowns} unknowns · {gb}"                  # Compact; no thousands separator (the rule of every count shown)
            if v.verdict == "refuse" and v.unknowns == 0 and v.message:
                text = f"{names[v.model]}: {v.message}"           # No mesh can be built (a slanted outline): the reason, not a memory sentence about 0 unknowns
                if v.model in SKIPPABLE_MODELS and len(self.doc.options.models) > 1:
                    text += "; it will be left out"
            elif v.verdict == "slow":
                text += "; slow"
            elif v.verdict == "refuse":
                text += (f"; above the memory limit, it will not run: use a cell of {v.cell_fit:.1f} mm or more" if v.cell_fit
                         else "; above the memory limit, it will not run")
            elif v.exceeds_available:
                text += "; more than the memory available now"
            # A fitting model is a dot in the verdict colour and the text in the hint colour (secondary); a slow or refused model keeps the verdict colour on the whole row
            if v.verdict == "ok" and not v.exceeds_available:
                rows.append(f'{th.verdict_dot(colours["ok"])}&nbsp;{html.escape(text)}')
            else:
                rows.append(f'{th.verdict_dot(colours[v.verdict])}&nbsp;<span style="color:{colours[v.verdict]}">{html.escape(text)}</span>')
            # The 3D solid and the FEM are only skipped when other models run next to them (api.SKIPPABLE_MODELS, the rule of api.simulate); any other refusal stops the run
            if v.verdict == "refuse" and (v.model not in SKIPPABLE_MODELS or len(self.doc.options.models) == 1):
                blocked = blocked or v.message
            # A mesh above what the direct solver takes needs pyamg: the box stays usable (a small board works without it), the row says what will happen
            if v.model == "fem" and v.verdict != "refuse":
                o = self.doc.options
                n_fem, need = fem_needs_pyamg(self.doc.problem, self.cell.value(), o.fem_gap_elements, o.fem_refine)
                if need:
                    # Next to other models the run leaves the FEM out (api.simulate); alone, the run would fail with that reason, so Run is blocked like a refusal
                    alone = len(self.doc.options.models) == 1
                    fit = fem_cell_for_direct(self.doc.problem, self.cell.value(), o.fem_gap_elements, o.fem_refine)
                    use = f"use a cell of {fit:.1f} mm or more" if fit else "use a coarser cell"            # Like the other models: say which cell to use
                    why = (f"FEM: {n_fem} unknowns, more than the direct solver takes; it needs the package pyamg (pip install pyamg) and "
                           + (f"will not run: install it or {use}" if alone else f"will be left out ({use} to keep it)"))
                    rows.append(f'{th.verdict_dot(colours["refuse"])}&nbsp;<span style="color:{colours["refuse"]}">' + html.escape(why) + "</span>")
                    if alone:
                        blocked = blocked or why
        self.cells_label.setText("<br>".join(rows))
        self.cells_label.setVisible(bool(rows))            # No empty strip under the cell size when no selected model is guarded (LPTN, Analytic)
        self.blocked = blocked
        self._style_run_button()

    def _auto_cell(self):
        """!
        @brief Set the cell from the heaters, enlarged to the smallest cell the memory guard accepts for the selected models, and say so.
        """
        models = tuple(k for k in GUARDED_MODELS if self.cb[k].isChecked())
        base = suggest_cell_mm(self.doc.problem)
        cell = suggest_cell_mm(self.doc.problem, models=models, fraction=self.doc.options.memory_fraction, laminate_params=self.doc.options.laminate_params(),
                              fem_params=self.doc.options.fem_params())
        self.cell.setValue(cell)
        # A board with imported copper has its own sentence (Auto is capped at 1 mm there, and above 1.5 mm the result is a screening estimate)
        note = copper.auto_cell_note(self.doc.problem, cell)
        self._set_status(note or (f"Auto: the cell was enlarged to {num(cell, 2)} mm to fit the memory limit." if cell > base + 1e-9 else ""))

    def _apply(self, *_):
        """!
        @brief Write the controls to the document options (at least one model stays selected).
        @param _ Ignored (extra arguments of the Qt signal).
        """
        if self._updating:
            return
        models = tuple(k for k, c in self.cb.items() if c.isChecked())
        if not models:
            self._updating = True
            self.cb["fvm"].setChecked(True)
            self._updating = False
            models = ("fvm",)
        # set_options emits state_changed, whose refresh shows the counts, the memory verdicts and the greyed settings: not repeated here (the memory check
        # counts the unknowns, which samples the copper, and runs at every keystroke of the cell field)
        # Only the boxes the user changed are written (a stored value that a box shows rounded or could not hold is never written back by another edit)
        changed = {}
        for box, key in ((self.cell, "cell_mm"), (self.rings, "lumped_rings"), (self.modes, "analytic_modes"), (self.hot, "hotspot_c"),
                         (self.lam_s, "laminate_s_max_mm"), (self.lam_n, "laminate_n_max"), (self.fem_gap, "fem_gap_elements"), (self.fem_ref, "fem_refine")):
            if box.value() != self._shown.get(box):
                changed[key] = box.value()
        self.doc.set_options(models=models, linear_solver=self.solver.currentData(), analytic_local_corrections=self.local.isChecked(), **changed)

    def set_checks(self, warnings):
        """!
        @brief Show the validity checks of the current design under the Run button.
        @param warnings List of warning strings from checks.check_input (validity, model limits, vias).
        """
        self.checks.set_warnings(warnings, self._element_name)

    def _element_name(self, kind, index):
        """!
        @brief The name of an element for the 'Select heater U1' button.
        @param kind Element kind ("heater", "zone", "heatsink", "via").
        @param index 0-based index.
        @return str The element's name, or its default name ("Heater 2"), or "" when the index is gone.
        """
        items = getattr(self.doc.problem, {"zone": "zones", "heater": "heaters", "heatsink": "heatsinks", "via": "vias"}.get(kind, ""), None)
        if items is None or not 0 <= index < len(items):
            return ""
        return getattr(items[index], "name", "") or f"{kind.capitalize()} {index + 1}"

    def _run_clicked(self):
        """!
        @brief The one button: it stops the calculation while one runs or waits, otherwise it asks for a run.
        """
        (self.cancel_requested if self._busy else self.run_requested).emit()

    def set_busy(self, busy):
        """!
        @brief Turn the Run button into the Stop button while any calculation (simulation, animation, profile run, analysis, power calculator) runs or waits.
        @param busy True while the calculation engine is busy.
        """
        self._busy = bool(busy)
        self._style_run_button()

    def set_hold(self, hold):
        """!
        @brief Keep the Run button disabled for a moment after a Stop, so that the second click of a double click on Stop does not start a new run.
        @param hold True while the hold lasts.
        """
        self._hold = bool(hold)
        self._style_run_button()

    def _style_run_button(self):
        """!
        @brief Text, tooltip and enabled state of the Run / Stop button: Stop is always usable; Run is off while a model is above the memory limit.
        """
        # The button is drawn as Stop (the 'stop' fill of the theme, red like the stop square of the tool bar) while a calculation runs
        if bool(self.run.property("stop")) != self._busy:
            self.run.setProperty("stop", self._busy)
            self.run.style().unpolish(self.run)
            self.run.style().polish(self.run)
        if self._busy:
            self.run.setText(self.STOP_TEXT)
            self.run.setToolTip(self.STOP_TIP)
            self.run.setEnabled(True)
            return
        self.run.setText(self.RUN_TEXT)
        self.run.setEnabled(not self.blocked and not self._running and not self._hold)
        self.run.setToolTip(f"Cannot run: {self.blocked}" if self.blocked else "Solve the selected models (F5).")
        # Why Run is grey is said next to the button (the status line of the footer, above the scrolled boxes), not only in a tooltip or below the fold
        reason = f"Cannot run: {self.blocked}" if self.blocked else ""
        if reason:
            self.status.setStyleSheet(f"color: {th.colors(th.current_name())['bad']};")
            self._set_status(reason)
        elif self.status.text().startswith("Cannot run: "):
            self._set_status("")
        if not reason:
            self.status.setStyleSheet("")

    def _set_status(self, text):
        """!
        @brief Write the line under the Run button and tell the main window (which shows the run state in its status bar too).
        @param text The line, "" for none.
        """
        self.status.setText(text)
        self.status_changed.emit(text)

    def set_running(self, running, text=""):
        """!
        @brief Enable or disable the Run button while a simulation runs.
        @param running True while running.
        @param text Status text.
        """
        self._running = running
        self._style_run_button()
        self._set_status(text)
        self.progress.setVisible(bool(running))
        if not running:
            self.progress.setRange(0, 100)
            self.progress.setValue(0)

    def set_progress(self, text, fraction):
        """!
        @brief Update the progress bar.
        @param text Status text.
        @param fraction Progress between 0 and 1.
        """
        self._set_status(text)
        self.progress.setVisible(True)
        # The FEM has no inner progress (one assembly and solve): an indeterminate bar says 'working', a fixed 66 % would say a number it does not know
        indeterminate = text.startswith("Solving FEM")
        self.progress.setRange(0, 0 if indeterminate else 100)
        if not indeterminate:
            self.progress.setValue(int(fraction * 100))
