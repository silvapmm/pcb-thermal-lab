#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file warning_box.py
@brief The warnings as an accordion inside a 'Warnings (N)' box (design A2 and B2 of docs/mockups-261): one closed row per warning with a round severity dot (the verdict tokens: red for a warning, amber for a note), a clean plain-text title and, at the end of the row, a label with the icon of the element type and its name that selects the element.
@details Used by the Simulation settings dock (the live input warnings, with the element label at the end of each row that names an element) and by the Results summary (the notes
         of the run, no label). The rows start closed; the rows that the user opened stay open when the list is refreshed (the live check runs after every edit).
         Keyboard: Tab reaches the row (Enter or Space opens it) and then the label (Enter or Space selects the element).
"""

import math

from PySide6.QtCore import QEvent, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QPainter, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..checks import line, warning_severity, warning_title
from . import theme as th
from .boxes import CollapsibleBox
from .dots import dot_pixmap, severity_token       # The one painter of the round verdict dot (also used by the memory lines)

ICON_GAP = 6          # Logical px between the expand arrow and the dot, and between the dot and the title (at least 5)
NAME_MAX_PX = 110     # Logical px: a longer element name is elided in the label (the full name is in its tooltip)
ROW_GAP = 2           # Logical px above a row and between its title and its opened text


class _HeadGlyphs(QWidget):
    """!
    @brief The expand arrow and the severity dot of a warning row, drawn beside a plain-text title.
    @details Not part of the rich text: the vertical position comes from the font metrics of the title (the centre of the lowercase letters of its first line,
             the ascent minus half the x-height), so that it holds for any font and any device pixel ratio, and the dot stays on the first line when the
             title wraps.
    """

    def __init__(self, severe, parent=None):
        """!
        @param severe True for the warning dot (red), False for the note dot (amber).
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.severe = bool(severe)
        self.open = False
        self.setAttribute(Qt.WA_TransparentForMouseEvents)    # A click goes to the row head
        self._geometry()

    def _geometry(self):
        """!
        @brief Compute sizes and the vertical centre from the font and fix the widget size.
        """
        fm = QFontMetricsF(self.font())
        self.size_px = max(10, round(fm.height() * 0.9))
        self.arrow_w = math.ceil(self.size_px * 0.6)
        # The centre of the lowercase letters of the first line, from the top of the title label
        self.centre_y = fm.ascent() - fm.xHeight() / 2.0
        self._width = self.arrow_w + ICON_GAP + self.size_px
        self._height = math.ceil(max(fm.height(), self.centre_y + self.size_px / 2.0 + 1))
        self.setFixedSize(self._width, self._height)

    def icon_token(self):
        """!
        @brief The theme token that colours the dot (the tokens of the memory verdicts).
        @return str "bad" (a warning) or "warn" (a note).
        """
        return severity_token(self.severe)

    def indent(self):
        """!
        @brief Logical width that the text of the opened warning is indented by (it lines up under the dot).
        @return int.
        """
        return self.arrow_w + ICON_GAP

    def set_state(self, severe=None, is_open=None):
        """!
        @brief Change the severity or the open state and redraw.
        @param severe New severity (None: keep).
        @param is_open New open state (None: keep).
        """
        if severe is not None:
            self.severe = bool(severe)
        if is_open is not None:
            self.open = bool(is_open)
        self.update()

    def paintEvent(self, event):
        """!
        @brief Draw the arrow (a small triangle in the text colour) and the dot, centred on the lowercase letters of the first line.
        @param event QPaintEvent.
        """
        dpr = self.devicePixelRatioF()
        snap = lambda v: round(v * dpr) / dpr              # Keep edges on physical pixels  # noqa: E731
        c = th.colors(th.current_name())
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        yc = snap(self.centre_y)
        a, h = self.arrow_w * 0.8, self.arrow_w * 0.9
        x0 = (self.arrow_w - a) / 2.0
        path = QPainterPath()
        if self.open:                                       # Pointing down
            path.moveTo(x0, yc - a * 0.35)
            path.lineTo(x0 + a, yc - a * 0.35)
            path.lineTo(x0 + a / 2.0, yc + a * 0.45)
        else:                                               # Pointing right
            path.moveTo(x0 + a * 0.1, yc - h / 2.0)
            path.lineTo(x0 + a * 0.1, yc + h / 2.0)
            path.lineTo(x0 + a * 0.1 + a * 0.8, yc)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(self.palette().windowText())
        p.drawPath(path)
        pm = dot_pixmap(self.size_px, dpr, c[self.icon_token()])
        p.drawPixmap(QPointF(self.arrow_w + ICON_GAP, snap(yc - self.size_px / 2.0)), pm)
        p.end()

    def changeEvent(self, event):
        """!
        @brief Recompute the sizes when the font changes and redraw when the palette changes.
        @param event QEvent.
        """
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self._geometry()
        if event.type() in (QEvent.FontChange, QEvent.PaletteChange):
            self.update()


class _Head(QWidget):
    """!
    @brief The clickable head of a warning row: the glyphs, then the plain-text title; a click or Space/Enter toggles the row.
    """

    clicked = Signal()

    def mousePressEvent(self, event):
        """!
        @brief A click on the head toggles the row.
        @param event QMouseEvent.
        """
        self.clicked.emit()

    def keyPressEvent(self, event):
        """!
        @brief Space and Enter toggle the row.
        @param event QKeyEvent.
        """
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


def severity_rank(warning):
    """!
    @brief Sort key of a warning in the list: a junction above its limit first, then the other warnings (alerts), then the notes.
    @param warning A warning (CheckWarning or plain string).
    @return int 0, 1 or 2 (the sort is stable: within a rank the order of the checks is kept).
    """
    if warning_severity(warning) != "alert":
        return 2
    return 0 if "the junction reaches" in str(warning) else 1


def display_title(title):
    """!
    @brief A title as written in the row: the unit with the degree sign, like the tables and the fields.
    @param title Title from checks.warning_title.
    @return str.
    """
    return title.replace(" degC", " °C")


class _ElementLabel(QPushButton):
    """!
    @brief The label at the end of a warning row: the icon of the element type and the element name; it selects the element.
    @details A flat push button. Space activates it as for any button; Enter does too (a plain button outside a dialog ignores Enter), so that the
             keyboard path is Tab to the label, then Enter or Space.
    """

    def keyPressEvent(self, event):
        """!
        @brief Enter and Return click the label like Space.
        @param event QKeyEvent.
        """
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)


class _TopicRow(QWidget):
    """!
    @brief One warning: a row with its dot, title and (when it names an element) the label that selects the element; a click on the head opens the full text.
    """

    toggled = Signal(bool)
    selected = Signal(str, int)

    def __init__(self, warning, open_=False, select=True, parent=None):
        """!
        @param warning The warning (CheckWarning with kind and index, or a plain string).
        @param open_ True when the row starts open.
        @param select True to offer the label that selects the element of the warning.
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.warning = warning
        self.title = warning_title(warning)
        self.severe = warning_severity(warning) == "alert"
        self._open = open_
        self.stale = False
        self.kind, self.index = getattr(warning, "kind", None), getattr(warning, "index", None)
        self.has_element = bool(select and self.kind is not None and self.index is not None)
        self.elem_name = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, ROW_GAP, 0, 0)
        lay.setSpacing(ROW_GAP)
        self.head = _Head()
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setFocusPolicy(Qt.StrongFocus)
        self.head.clicked.connect(lambda: self.set_open(not self._open))
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(0, 0, 3, 0)
        hl.setSpacing(ICON_GAP)
        self.glyphs = _HeadGlyphs(self.severe)
        hl.addWidget(self.glyphs, 0, Qt.AlignTop)
        # Plain text (a title names elements of the project: never read as markup); it wraps in a narrow dock, so nothing makes the dock scroll sideways
        self.title_label = QLabel(display_title(self.title))
        self.title_label.setTextFormat(Qt.PlainText)
        self.title_label.setWordWrap(True)
        self.title_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.title_label.setMinimumWidth(1)                   # A wrapped label's minimum is its longest word: the dock never grows because of a long title
        self.title_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        hl.addWidget(self.title_label, 1, Qt.AlignTop)
        self.button = None
        if self.has_element:
            # The label sits at the END of the row, after the title, one title line (plus the border) high
            self.button = _ElementLabel()
            self.button.setCursor(Qt.PointingHandCursor)
            self.button.setFlat(True)
            self.button.setFocusPolicy(Qt.StrongFocus)
            self.button.setIconSize(QSize(12, 12))
            self.button.setFixedHeight(self.glyphs.height() + 2)
            self.button.clicked.connect(self._emit)
            hl.addWidget(self.button, 0, Qt.AlignTop)
        lay.addWidget(self.head)
        self.text = QLabel(str(warning))
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.PlainText)             # The text names elements of the project: never read as markup
        self.text.setContentsMargins(self.glyphs.indent(), 0, 0, 0)
        lay.addWidget(self.text)
        self._apply()

    def _emit(self):
        """!
        @brief Ask for the selection of the element (not while the list is stale).
        """
        if self.has_element and not self.stale:
            self.selected.emit(self.kind, self.index)

    def set_label_name(self, name):
        """!
        @brief Put the name of the element in the label (elided when long; the full name stays in the tooltip and the accessible name).
        @param name Element name, or "" to show only the type.
        """
        self.elem_name = name or ""
        # The label already names the element: the title drops its leading 'Name:' so that the name is not read twice and the title wraps later
        shown = display_title(self.title)
        if name and shown.lower().startswith(name.lower() + ":"):
            # The short title is taken again from the text WITHOUT the name: the length budget of warning_title (TITLE_MAX) counted the name, so a long
            # designator cut the clause short ('63 % of the footprint is outside…') although the name itself moved to the label (review of the branch)
            text = " ".join(line(self.warning).split())          # The short form of the warning when it has one, as warning_title reads it
            rest = text[len(name) + 1:].strip() if text.lower().startswith(name.lower() + ":") else shown[len(name) + 1:].strip()
            shown = display_title(warning_title(rest))
        self.title_label.setText(shown)
        self._apply()

    def is_open(self):
        """!
        @brief Whether the text is shown.
        @return bool.
        """
        return self._open

    def set_open(self, is_open):
        """!
        @brief Open or close the row.
        @param is_open True to open.
        """
        if bool(is_open) != self._open:
            self._open = bool(is_open)
            self._apply()
            self.toggled.emit(self._open)

    def set_stale(self, stale):
        """!
        @brief Disable the label while the list is out of date (its element numbers may belong to another element now).
        @param stale True when the design was edited and the check has not run again.
        """
        self.stale = bool(stale)
        self._apply()

    def _apply(self):
        """!
        @brief Draw the row again: dot and arrow state, accessible texts, the label of the element, and show or hide the text.
        """
        self.glyphs.set_state(self.severe, self._open)
        # The dot is only a picture: the severity is also in the accessible name and in the tooltip, so that a colour is never the only carrier
        word = "Warning" if self.severe else "Note"
        self.head.setAccessibleName(f"{word}: {display_title(self.title)}")
        self.head.setAccessibleDescription("open" if self._open else "closed")
        self.glyphs.setAccessibleName(word)
        # The title wraps in a narrow dock and is never cut; the tooltip has it whole (and the full name of the element is in the tooltip of the label)
        self.head.setToolTip(f"{word}: {display_title(self.title)}. " + ("Click to read it." if not self._open else "Click to close it."))
        self.text.setVisible(self._open)
        if self.button is None:
            return
        c = th.colors(th.current_name())
        what = f"Select {self.kind} {self.elem_name}".strip() + " on the board"
        shown = self.elem_name or self.kind
        fm = self.button.fontMetrics()
        elided = fm.elidedText(shown, Qt.ElideRight, NAME_MAX_PX)
        self.button.setText(elided)
        self.button.setIcon(th.tool_icon(self.kind, th.current_name(), 12))
        self.button.setToolTip(what + ("." if self.stale is False else ". Out of date until the check runs again."))
        self.button.setAccessibleName(what)
        self.button.setEnabled(not self.stale)
        # The name takes the colour of the severity (the tokens of the memory verdicts); hover in the link colour, focus ring in the accent
        ink = c[severity_token(self.severe)]
        self.button.setStyleSheet(
            f"QPushButton{{border:1px solid {c['border']}; border-radius:8px; padding:0px 6px 0px 3px; color:{ink}; background:transparent; text-align:left;}}"
            f"QPushButton:hover{{border:1px solid {c['link']}; color:{c['link']};}}"
            f"QPushButton:focus{{border:1px solid {c['accent']};}}"
            f"QPushButton:disabled{{color:{c['muted']};}}")

    def changeEvent(self, event):
        """!
        @brief Redraw in the new colours when the palette changes.
        @param event QEvent.
        """
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange and hasattr(self, "text"):
            self._apply()


class WarningAccordion(QWidget):
    """!
    @brief The 'Warnings (N)' box: a list of closed rows with clean titles; hidden when there is no warning.
    """

    warning_clicked = Signal(str, int)

    def __init__(self, dock, select=True, parent=None):
        """!
        @param dock Key of the dock that holds the box (the state of the box is kept under it).
        @param select True for the live list of the Simulation dock (rows get the label that selects the element); False for the notes of a run.
        @param parent Qt parent.
        """
        super().__init__(parent)
        self.select = select
        self.warnings = []
        self.stale = False
        self.rows = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.box = CollapsibleBox("Warnings", dock, section="warnings")
        lay.addWidget(self.box)
        self.body = QVBoxLayout(self.box.body)
        self.body.setContentsMargins(4, 4, 0, 0)
        self.setVisible(False)

    def set_warnings(self, warnings, names=None):
        """!
        @brief Show a list of warnings, each as a closed row (a row the user had opened stays open when its title is the same).
        @param warnings List of warnings; those with attributes kind and index (checks.CheckWarning) get the element label when `select` is on.
        @param names Optional function (kind, index) -> element name, for the element label.
        """
        opened = {r.title for r in self.rows if r.is_open()}
        for r in self.rows:
            r.setParent(None)
            r.deleteLater()
        self.rows = []
        self.warnings = sorted(warnings, key=severity_rank)         # Junction above its limit, then warnings, then notes; stable within each
        self.stale = False
        self.box.setTitle(f"Warnings ({len(self.warnings)})")
        for w in self.warnings:
            row = _TopicRow(w, warning_title(w) in opened, self.select)
            if names is not None and row.has_element:
                row.set_label_name(names(row.warning.kind, row.warning.index))
            row.selected.connect(self._selected)
            self.body.addWidget(row)
            self.rows.append(row)
        self.setVisible(bool(self.warnings))

    def text(self):
        """!
        @brief The full text of every warning, for tests and for copying.
        @return str.
        """
        return "\n\n".join(str(w) for w in self.warnings)

    def _selected(self, kind, index):
        """!
        @brief Pass on a click on the element label of a row.
        @param kind Element kind.
        @param index 0-based element index.
        """
        if not self.stale:
            self.warning_clicked.emit(kind, index)

    def set_stale(self):
        """!
        @brief Mark the list as out of date (the design was edited and not yet checked): the element labels stop working.
        """
        if self.warnings and not self.stale:
            self.stale = True
            for r in self.rows:
                r.set_stale(True)

    def recolour(self):
        """!
        @brief Draw the rows again after a change of theme.
        """
        for r in self.rows:
            r._apply()
        self.box._apply()

    def set_max_height(self, height):
        """!
        @brief Kept for the callers of the old list: the box lives in the scrolled part of its dock and needs no height limit.
        @param height Ignored.
        """
