#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file animation.py
@brief Animation tab: compute the power-step transient and play the evolution of the temperature field.

The frames come from the implicit time stepping of the same matrices as the steady solution
(`fvm.solve_transient`), so the time axis is real time in seconds.
"""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from .. import analytic, fdm, fvm, plots
from ..results import model_full_label
from .results_view import _mpl_theme, _paint_figure, redraw_pending, redraw_when_shown
from .display import DisplayState


class AnimationTab(QWidget):
    """!
    @brief Controls, canvas and playback of the heat evolution.
    """

    compute_requested = Signal(dict)
    warnings_changed = Signal(list)      # The limits of the model met by the last animation, for the Results summary

    def __init__(self, theme="dark", parent=None, display=None):
        """!
        @param theme Colour theme name.
        @param parent Qt parent.
        @param display The shared DisplayState of the maps (a private one when None): underlay, opacity, View and colour map are read from it.
        """
        super().__init__(parent)
        self.display = display if display is not None else DisplayState(self)
        self.theme, self.tr, self.problem = theme, None, None
        self._frame, self._updating = 0, False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._advance)

        self.t_end = QDoubleSpinBox()
        self.t_end.setAccessibleName("Duration")                # Screen readers: the labels of this row are not buddies
        self.t_end.setRange(0.1, 1e6)
        self.t_end.setDecimals(1)
        self.t_end.setValue(300.0)
        self.t_end.setSuffix(" s")
        self.frames = QSpinBox()
        self.frames.setAccessibleName("Frames")
        self.frames.setRange(10, 400)
        self.frames.setValue(60)
        self.model = QComboBox()
        self.model.setAccessibleName("Model")
        for key in ("fvm", "fdm", "analytic"):
            self.model.addItem(model_full_label(key), key)
        self.model.setToolTip("Model of the animation. Analytic: instant; FDM: the FVM time stepping on grid points; FEM (when ticked in the Models list): finite elements "
                              "that resolve the thickness of the board, the one to believe in the first seconds, slower.")
        self.scheme = QComboBox()
        self.scheme.setAccessibleName("Scheme")
        # Crank-Nicolson first, so it is the default of the box since 2.9.0 (it was implicit Euler: 0.7 to 1.9 % low after the first seconds, 12 to 17 % at the first frame)
        self.scheme.addItem("Crank-Nicolson (accurate)", 0.5)
        self.scheme.addItem("Implicit Euler (robust)", 1.0)
        self.spacing = QComboBox()
        self.spacing.setAccessibleName("Spacing")
        self.spacing.addItem("Logarithmic time", True)
        self.spacing.addItem("Linear time", False)
        self.t_end.setToolTip("Length of the animated power step, s (preset: a few board time constants).")
        self.frames.setToolTip("Number of frames computed.")
        self.scheme.setToolTip("Time stepping. Crank-Nicolson (the default; the first frames in quarter steps, opened by two half steps) is second order: within 0.13 % of the peak rise after the "
                               "first seconds. Implicit Euler is first order and always rises monotonically, but at the default frames it reads the peak 0.7 to 1.9 % low and its first frame 12 to 17 % low on the example board.")
        self.spacing.setToolTip("Frame spacing in time: logarithmic (early heating in detail) or linear.")
        self.compute = QPushButton("Compute")
        self.compute.setToolTip("Compute the response to the power switched on at t = 0.")
        self.compute.setObjectName("primary")
        self.compute.clicked.connect(self._request)
        self.status = QLabel("Set the duration and compute the response to the heater power switched on at t = 0.")
        self.status.setWordWrap(True)

        self.layer_value = 0                            # The layer of the toolbar choice (a single layer here)
        self.play = QPushButton("Play")
        self.play.setCheckable(True)
        self.play.toggled.connect(self._toggle_play)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("Time of the frame")
        self.slider.setRange(0, 0)
        self.slider.valueChanged.connect(self._show_frame)
        self.fps = QSpinBox()
        self.fps.setAccessibleName("Speed")
        self.fps.setRange(1, 60)
        self.fps.setValue(12)
        self.fps.setSuffix(" fps")
        self.slider.setToolTip("Drag to a moment of the response.")
        self.fps.setToolTip("Playback speed, frames per second.")
        self.play.setToolTip("Play or pause the animation.")
        self.export = QPushButton("Export GIF…")
        self.export.setToolTip("Save the animation as a GIF file.")
        self.export.clicked.connect(self._export_gif)

        # Two rows (what is computed, then how): in one row the settings made the Results tab about 1040 px wide, which the
        # main window took from its side docks
        top = QHBoxLayout()
        for lbl, w in (("Model", self.model), ("Duration", self.t_end), ("Frames", self.frames)):
            top.addWidget(QLabel(lbl))
            top.addWidget(w)
        top.addStretch(1)
        how = QHBoxLayout()
        for lbl, w in (("Scheme", self.scheme), ("Spacing", self.spacing)):
            how.addWidget(QLabel(lbl))
            how.addWidget(w)
        how.addWidget(self.compute)
        how.addStretch(1)
        play = QHBoxLayout()
        for w in (self.play, self.slider):
            play.addWidget(w, 1 if w is self.slider else 0)
        play.addWidget(QLabel("Speed"))                 # The layer is the one choice of the main toolbar
        play.addWidget(self.fps)
        play.addWidget(self.export)
        self.fig = Figure(layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        _paint_figure(self.fig, theme)                  # Before the first result the empty figure was white on the dark theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(top)
        lay.addLayout(how)
        lay.addWidget(self.status)
        lay.addWidget(self.canvas, 1)
        lay.addLayout(play)
        self._set_enabled(False)
        self.fps.valueChanged.connect(lambda v: self.timer.setInterval(int(1000 / v)))
        self.display.changed.connect(lambda _what: self.redraw())       # A change of the shared display choice draws the frame again

    def set_ticked_models(self, models):
        """!
        @brief Offer the comparison FEM in the model chooser while it is ticked in the Models list (the choice in force is kept).
        @param models Model keys ticked in the options.
        @return None.
        """
        have = self.model.findData("fem") >= 0
        if ("fem" in models) == have:
            return
        current = self.model.currentData()
        if have:
            self.model.removeItem(self.model.findData("fem"))
        else:
            self.model.addItem(model_full_label("fem"), "fem")
        self.model.setCurrentIndex(max(self.model.findData(current), 0))

    def _set_enabled(self, on):
        """!
        @brief Enable the playback controls only when a transient result exists.
        @param on True when a result is available.
        """
        for w in (self.play, self.slider, self.fps, self.export):
            w.setEnabled(on)

    def set_theme(self, theme):
        """!
        @brief Change the plot theme.
        @param theme "dark" or "light".
        """
        self.theme = theme
        _paint_figure(self.fig, theme)                  # Also when nothing is drawn yet (the early return of the redraw)
        self.canvas.draw_idle()
        self._redraw()

    def suggest_duration(self, seconds):
        """!
        @brief Put a sensible default duration (a few time constants) into the control.
        @param seconds Duration in seconds.
        """
        self.t_end.setValue(float(round(seconds, 1)))

    def _request(self):
        """!
        @brief Ask the main window to compute the transient with the current controls.
        """
        self.compute.setEnabled(False)
        self.status.setText("Computing…")
        self.compute_requested.emit({"t_end": self.t_end.value(), "n_out": self.frames.value(),
                                     "theta_scheme": self.scheme.currentData(), "model": self.model.currentData(),
                                     "log_times": self.spacing.currentData()})

    def computing_failed(self, message):
        """!
        @brief Show a failure and re-enable the button.
        @param message Error text.
        """
        self.compute.setEnabled(True)
        self.status.setText(f"Failed: {message}")

    def set_result(self, tr, problem):
        """!
        @brief Show a computed transient and start at the last frame.
        @param tr TransientResult.
        @param problem The Problem it belongs to.
        """
        self.timer.stop()
        self.play.setChecked(False)
        self.tr, self.problem = tr, problem
        self.display.clear_cache()                      # The copper pictures belong to the problem of this animation
        self._updating = True
        self.slider.setRange(0, len(tr.times) - 1)
        self._updating = False
        self.compute.setEnabled(True)
        self._set_enabled(True)
        tau = tr.time_constant()
        text = (f"Steady Tmax {tr.steady_t_max:.1f} °C (column); the hottest point reaches 63 % at "
                f"{tau:.1f} s. {len(tr.times) - 1} frames up to {tr.times[-1]:.0f} s.")
        # Limits of the model met by this run (the Analytic with a heatsink): the animation has no Results summary, so they are shown here.
        # getattr: a result computed before the field existed has none
        warns = list(getattr(tr, "warnings", None) or [])
        self.status.setText(text + "".join(f"\nWarning: {w}" for w in warns))
        self.status.setToolTip("\n".join(warns))
        self.warnings_changed.emit(warns)                         # The Results summary lists them too (a transient with a heatsink in the Analytic model)
        self._frame = len(tr.times) - 1
        self.slider.setValue(self._frame)
        self._redraw()

    def set_layer(self, value):
        """!
        @brief Show the layer chosen in the toolbar.
        @param value Layer index (0-based).
        """
        value = max(int(value), 0)
        if value != self.layer_value:
            self.layer_value = value
            redraw_when_shown(self, self._redraw)          # A hidden tab is drawn when it is shown (the layer box moves every map at once)

    def showEvent(self, e):
        """!
        @brief Draw the frame that a layer change left pending while the tab was hidden.
        @param e QShowEvent.
        """
        super().showEvent(e)
        redraw_pending(self, self._redraw)

    def _layer_index(self):
        """!
        @brief The layer drawn, kept on the board of the transient.
        @return int in 0..layers-1.
        """
        n = self.problem.board.layers if self.problem is not None else 1
        return min(max(self.layer_value, 0), n - 1)

    def map_view(self):
        """!
        @brief The MapView of the shared display choice (the Terrain relief is not drawn in motion: Current is used instead).
        @return plots.MapView or None (Current without an underlay: the original picture, call for call).
        """
        return self.display.map_view("animation", self.theme, allow_terrain=False)

    def redraw(self):
        """!
        @brief Draw the current frame again (the look or the project's underlay changed).
        """
        self._redraw()

    def _redraw(self, *_):
        """!
        @brief Draw the current frame with a colour scale fixed over the whole animation.
        @param _ Ignored (extra arguments of the Qt signal).
        """
        if self._updating or self.tr is None:
            return
        tr, l = self.tr, self._layer_index()
        dx, dy = plots.frame_spacing(tr, self.problem)
        k = self.slider.value()
        with _mpl_theme(self.theme):
            plots.draw_field(self.fig, tr.frames[k, l], self.problem, dx, dy, cmap=self.display.cmap,
                             vmin=tr.ambient, vmax=float(tr.frames[:, l].max()), layer=l, label=plots.COLUMN_LABEL,
                             title=f"Layer {l + 1}   t = {tr.times[k]:.2f} s   Tmax = {tr.t_max[k]:.1f} °C", view=self.map_view())
        _paint_figure(self.fig, self.theme)
        self.canvas.draw_idle()

    def _show_frame(self, k):
        """!
        @brief Slider moved.
        @param k Frame index.
        """
        self._frame = k
        self._redraw()

    def _toggle_play(self, on):
        """!
        @brief Start or stop the playback.
        @param on True to play.
        """
        self.play.setText("Pause" if on else "Play")
        if on and self.tr is not None:
            if self.slider.value() >= self.slider.maximum():
                self.slider.setValue(0)
            self.timer.start(int(1000 / self.fps.value()))
        else:
            self.timer.stop()

    def _advance(self):
        """!
        @brief Timer tick: next frame, stop at the end.
        """
        if self.slider.value() >= self.slider.maximum():
            self.play.setChecked(False)
        else:
            self.slider.setValue(self.slider.value() + 1)

    def _export_gif(self):
        """!
        @brief Save the animation of the chosen layer as a GIF.
        """
        if self.tr is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export animation", "heat_evolution.gif", "GIF (*.gif)")
        if path:
            plots.save_transient_gif(self.tr, self.problem, path, layer=self._layer_index(),
                                     fps=self.fps.value(), cmap=self.display.cmap, view=self.map_view())
            self.status.setText(f"Saved {path}")
