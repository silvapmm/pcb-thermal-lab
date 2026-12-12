#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file plots.py
@brief Matplotlib figures shared by the command line tool and the GUI.

@details Every `draw_*` function renders into a Figure it is given (no pyplot, no global state), so
the GUI can embed the figure in a Qt canvas and the command line can save it to a file. The
`plot_*` and `save_*` wrappers create an off-screen Figure and write a PNG or GIF.
"""

import functools
import math
import re
import warnings
from dataclasses import dataclass, field as dc_field

import matplotlib
import numpy as np
from matplotlib import ticker, transforms
from matplotlib.backends.backend_agg import FigureCanvasAgg, RendererAgg
from matplotlib.cm import ScalarMappable
from matplotlib import patheffects
from matplotlib.colors import Normalize
from matplotlib.patches import Polygon as MplPolygon
from matplotlib.figure import Figure
from scipy import ndimage

from . import thickness
from .analysis import extreme_points
from .compare import readout_name
from .geometry import points_in_polygon, zone_fill
from .numfmt import PLAIN_MAX, PLAIN_MIN, eng, num, signed_fixed
from .results import model_color, model_label, model_order, short_name

CMAPS = ("inferno", "hot", "viridis", "plasma", "magma", "turbo", "coolwarm")

# Ways of drawing a map (the "View" combo of the Results tabs); "current" is the cells as solved and the only mode of the files and the report
VIEW_MODES = ("current", "smooth", "terrain")
VIEW_LABELS = {"current": "Current", "smooth": "Smooth", "terrain": "Terrain"}
COPPER_IMAGE_PIXELS = 640            # Longest side of the copper picture under the map (zones are rasterised on it; masks are reduced to it)
UPSAMPLE_PIXELS = 1_500_000          # Most pixels of the upsampled field of Terrain and of the contours (the factor shrinks to fit)
MAX_CONTOURS = 60                    # A contour step that would draw more lines than this is made larger
TERRAIN_RELIEF = 0.15                # Height of the Terrain relief over the whole range of the field, as a fraction of the longest side of the map
TERRAIN_STRENGTH = 1.0               # Gain of the illumination change against flat ground (soft light: flat ground keeps the colours of the bar)


def engineering_ticks(fig):
    """!
    @brief Write the tick labels of every numeric axis of a figure with the number format of the program (plain decimal in the window, engineering notation outside it).
    @param fig Matplotlib figure (axes and colour bars included).
    @return The figure.
    @note Category axes (the labels of a bar chart) keep their own labels; the unit stays in the axis label.
    """
    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            if isinstance(axis.get_major_formatter(), (ticker.ScalarFormatter, ticker.LogFormatter)):
                axis.set_major_formatter(_ProgramFormatter())
                if axis.get_scale() == "log":
                    lo, hi = axis.get_view_interval()
                    if lo > 0 and np.log10(hi / lo) > 6.0:
                        # A tick per decade, written 10.00E-6, 100.00E-6, 1.00E-3, ..., crowds the axis: one every three decades is the step of the notation
                        axis.set_major_locator(ticker.LogLocator(base=1000.0, numticks=20))
    return fig


class _ProgramFormatter(ticker.Formatter):
    """!
    @brief Tick formatter with the number format of the program that keeps the labels of an axis distinct.

    @note A fixed four significant digits wrote the same label on several ticks of a narrow range (85.300 to 85.320 gave
          "85.3" four times, 25.0000 to 25.0004 gave "25" on every tick), where the default formatter uses an offset.
          The digits grow until the labels differ.
    """

    def __call__(self, value, pos=None):
        """!
        @brief Label of one value (also the cursor read-out).
        @param value Tick value.
        @param pos Tick position (unused).
        @return str Label.
        """
        return num(value, 4)

    def format_ticks(self, values):
        """!
        @brief Labels of all the ticks of an axis, with as many digits as needed for them to differ.
        @param values Tick values.
        @return list of str.
        """
        values = list(values)
        distinct = len(set(values))
        for digits in range(4, 13):
            labels = [num(v, digits) for v in values]
            if len(set(labels)) == distinct:
                return labels
        for decimals in range(3, 10):                    # A narrow range outside the plain window: more decimals in the mantissa
            labels = [eng(v, decimals) if v != 0 and not PLAIN_MIN <= abs(v) < PLAIN_MAX else num(v, 12) for v in values]
            if len(set(labels)) == distinct:
                return labels
        return labels


def _with_engineering_ticks(draw):
    """!
    @brief Decorator of the draw_* functions: after drawing, give the axes the number format of the program.
    @param draw A function whose first argument is the figure.
    @return The wrapped function with the same name, documentation and result.
    """
    @functools.wraps(draw)
    def wrapper(fig, *args, **kwargs):
        """!
        @brief Draw, then format the ticks.
        @param fig Figure.
        @param args Positional arguments of the drawing function.
        @param kwargs Keyword arguments of the drawing function.
        @return What the drawing function returns.
        """
        result = draw(fig, *args, **kwargs)
        engineering_ticks(fig)
        return result
    return wrapper


COLLAPSE_WARNING = "constrained_layout not applied because axes sizes collapsed to zero"   # Start of the Matplotlib message of a canvas too small for its decorations


def draw_unless_collapsed(fig, draw):
    """!
    @brief Draw a constrained-layout figure; when the canvas is too small for the axes decorations (Matplotlib then warns and leaves the axes unplaced) draw it blank instead.
    @details Matplotlib cannot lay out a figure whose decorations (titles, labels, an outside legend) take the whole canvas, as in a window dragged very small, and
             warns at every paint. The draw is tried once with that one warning caught; when it fired, the axes and the legends are hidden for a second, blank draw
             and the layout engine and visibility are restored, so the next draw (the canvas grew) lays the chart out as usual. At a size where the layout succeeds
             nothing changes: the same draw, the same pixels. Every other warning is passed on untouched.
    @note Only the collapse message gets a filter of its own ("always", so that every paint can tell, also under `-W error`); the other warnings meet the
          filters in force where they are raised (module filters, "ignore", "error"), are only recorded here and are handed on unchanged.
          Review: the first version set `simplefilter("always")` for every warning and re-raised the others with `warn_explicit`, which names the module
          by its file path, so a filter on a module name (pytest's `filterwarnings`, `-W ...:module`) no longer applied: an ignored library warning was
          shown and an "error" one was not raised.
    @note `warnings.catch_warnings` changes process-wide state: call this from the GUI thread only (Qt paints there; the solvers run in a worker process).
          Entering and leaving it also resets the "once per place" memory of the warnings module, so a "default" warning raised again anywhere in the
          process after a guarded paint is shown again (measured: 3 times over 3 paints instead of 1). The program shows no Python warning to the user
          (they go to stderr), so this is accepted; the cost is about 1 microsecond per paint.
    @param fig Figure (its canvas is the one `draw` paints).
    @param draw Callable with no argument that paints the figure (for example the canvas draw of the base class).
    @return bool True when the canvas was too small and a blank figure was drawn.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.filterwarnings("always", message=re.escape(COLLAPSE_WARNING), category=UserWarning)   # Prepended: wins over the filters in force for this one message
        draw()
    collapsed = False
    for w in caught:
        if issubclass(w.category, UserWarning) and str(w.message).startswith(COLLAPSE_WARNING):
            collapsed = True
        else:
            # Not ours: it already passed the filters in force where it was raised (else it would not be recorded), so it is shown as is, without a second
            # filtering (warn_explicit would filter it again under its file path instead of its module name). _showwarnmsg is the hook warn() itself ends
            # in; it honours a replaced showwarning and a recording catch_warnings (pytest)
            show = getattr(warnings, "_showwarnmsg", None)
            if show is not None:
                show(w)
            else:                                                       # A Python without the hook: filtered again (module filters may then miss it)
                warnings.warn_explicit(w.message, w.category, w.filename, w.lineno, source=w.source)
    if not collapsed:
        return False
    hidden = [a for a in list(fig.axes) + list(fig.legends) if a.get_visible()]
    engine = fig.get_layout_engine()
    for a in hidden:
        a.set_visible(False)
    fig.set_layout_engine("none")                    # Nothing left to place: no layout, no warning
    try:
        draw()
    finally:
        for a in hidden:
            a.set_visible(True)
        fig.set_layout_engine(engine)
    return True


def new_figure(width=7.0, height=4.5):
    """!
    @brief Create an off-screen figure that can be saved without a display.
    @param width Width in inches.
    @param height Height in inches.
    @return Figure with an Agg canvas attached.
    """
    fig = Figure(figsize=(width, height), layout="constrained")
    FigureCanvasAgg(fig)
    return fig


def _off_board(field, problem, dx, dy):
    """!
    @brief The field with the samples that lie off a non-rectangular board replaced by NaN (drawn blank).
    @param field Array (ny, nx) of cell or node values.
    @param problem The Problem (board outline).
    @param dx Spacing along x in metres.
    @param dy Spacing along y in metres.
    @return The same array for a rectangular board, a copy with NaN outside the outline otherwise.
    """
    b = problem.board
    if not b.has_outline():
        return field
    xs, ys, _ = _field_axes(field, problem, dx, dy)
    X, Y = np.meshgrid(xs / 1000.0, ys / 1000.0)
    return np.where(points_in_polygon(X, Y, b.outline), field, np.nan)


def _outline(ax, problem, layer):
    """!
    @brief Draw heater, heatsink, zone and via outlines of one layer on an axis (coordinates in mm).
    @param ax Matplotlib axis.
    @param problem The Problem that owns the elements.
    @param layer 0-based layer index.
    """
    if problem.board.has_outline():
        o = np.vstack([problem.board.outline, problem.board.outline[:1]]) * 1000.0
        ax.plot(o[:, 0], o[:, 1], color="white", lw=1.4)
    for z in problem.zones:
        if z.layer == layer:
            p = np.vstack([z.polygon, z.polygon[:1]]) * 1000.0
            ax.plot(p[:, 0], p[:, 1], color="#7ee787", lw=0.8, ls="-", alpha=0.6)
    for h in problem.heaters:
        if h.layer == layer:
            p = np.vstack([h.polygon, h.polygon[:1]]) * 1000.0
            ax.plot(p[:, 0], p[:, 1], color="white", lw=1.2, ls="--")
    for s in problem.heatsinks:
        if s.layer == layer:
            p = np.vstack([s.polygon, s.polygon[:1]]) * 1000.0
            ax.plot(p[:, 0], p[:, 1], color="cyan", lw=1.2, ls=":")
    if problem.vias:
        ax.plot([v.x * 1000.0 for v in problem.vias], [v.y * 1000.0 for v in problem.vias], "k.", ms=3)


MAX_MARK_COLOUR = "#ef5350"   # The red of the `bad` token: the same ring as the map on the board (gui/canvas.py)
MIN_MARK_COLOUR = "#3aa0ff"   # The blue of the `heatsink` token: the coolest point
FLAT_FIELD_K = 1e-9           # A field flatter than this has no hottest or coolest point worth marking


def _mark_extremes(ax, field, problem, dx, dy, hot_mm=None):
    """!
    @brief Mark the hottest (red ring) and the coolest (blue ring) sample of the field AS DRAWN, like the map on the board.
    @details The field is the one handed to the map (cells off the outline already NaN, in the solved frame of a LPTN or Analytic outline board), so the marks sit on the
             samples that the colour bar's ends belong to. The first sample wins a tie; a field flatter than `FLAT_FIELD_K` marks nothing.
    @param ax Matplotlib axis (coordinates in mm).
    @param field Array (ny, nx) of temperatures, NaN off the board.
    @param problem The Problem whose frame the field is drawn in (the solved rectangle for a stretched map).
    @param dx Spacing along x in metres of that field.
    @param dy Spacing along y in metres of that field.
    @param hot_mm Optional (x, y) in mm, in the frame of `problem`, where the model reports its hottest point; the red ring goes there and only the blue
           ring is computed from the field. None computes both.
    @return The result of `analysis.extreme_points`, or None when nothing was marked.
    """
    f = np.asarray(field, float)
    xs, _ys, _ext = _field_axes(f, problem, dx, dy)
    nodes = bool(xs[0] == 0.0)          # A node field starts at 0, cell values at half a cell
    ext = extreme_points(f, None, dx, dy, nodes)
    if ext is None or ext["tmax"] - ext["tmin"] < FLAT_FIELD_K:
        return None
    if hot_mm is not None:
        ext["pmax"] = (float(hot_mm[0]), float(hot_mm[1]))      # The model's own Tmax point; the field only gives the cold end
    for key, colour in (("pmin", MIN_MARK_COLOUR), ("pmax", MAX_MARK_COLOUR)):
        x, y = ext[key]
        ax.plot(x, y, "o", ms=10, mfc="none", mec="white", mew=3.4, zorder=6)            # Halo so that it reads on any colour map
        ax.plot(x, y, "o", ms=10, mfc="none", mec=colour, mew=1.7, zorder=7)
    return ext


EQUIVALENT_LABEL = "rectangle solved (same area as the outline"


def _solved_view(problem, dx, dy, scale):
    """!
    @brief The geometry that the LPTN and Analytic models really solved for a board with an outline.
    @details They solve `Problem.equivalent_rectangle` (box, positions, zones, vias and heatsinks scaled by s about the origin, parts of the
             same size moved to the scaled centre) and the result is stretched back by 1/s onto the real box (`api._run_model`). Drawing the
             field on its solved spacing (dx s, dy s) with the elements of that rectangle puts the field, the parts and the dashed edge in one
             frame, so the drawn rectangle has the size its legend gives.
    @param problem The Problem with an outline.
    @param dx Spacing along x of the stretched field in metres.
    @param dy Spacing along y of the stretched field in metres.
    @param scale s of `Problem.equivalent_rectangle` (0 < s <= 1).
    @return Tuple (rectangular Problem as solved, dx_solved, dy_solved).
    """
    q, _ = problem.equivalent_rectangle()
    return q, dx * scale, dy * scale


def _equivalent_lines(ax, problem, solved, color):
    """!
    @brief Draw the edge of the solved rectangle (dashed, `color`) and the real outline (thin grey) for comparison.
    @param ax Matplotlib axis (coordinates in mm).
    @param problem The Problem with the real outline.
    @param solved The rectangular Problem that was solved (`_solved_view`).
    @param color Colour of the dashed edge.
    @return List of the two Line2D (for a legend).
    """
    W, H = solved.board.width * 1000.0, solved.board.height * 1000.0
    rect, = ax.plot([0, W, W, 0, 0], [0, 0, H, H, 0], color=color, lw=1.8, ls=(0, (6, 3)), clip_on=False, zorder=5,
                    label=f"{EQUIVALENT_LABEL}, {W:.1f} × {H:.1f} mm)")
    o = np.vstack([problem.board.outline, problem.board.outline[:1]]) * 1000.0
    real, = ax.plot(o[:, 0], o[:, 1], color="#9a9a9a", lw=1.0, ls=":", zorder=4, label="real outline")
    return [rect, real]


def _field_axes(field, problem, dx, dy):
    """!
    @brief Sample positions and image extent of a field that holds either cell values or values at grid points.
    @details A node field (finite-difference model) has one more sample than the board has cells along each axis.
    @param field Array (ny, nx).
    @param problem The Problem (board size).
    @param dx Spacing along x in metres.
    @param dy Spacing along y in metres.
    @return Tuple (xs_mm, ys_mm, extent_mm) with extent = [x0, x1, y0, y1] of the image.
    """
    ny, nx = field.shape
    b = problem.board
    nodes = nx == int(round(b.width / dx)) + 1 and ny == int(round(b.height / dy)) + 1
    off = 0.0 if nodes else 0.5
    xs, ys = (np.arange(nx) + off) * dx * 1000.0, (np.arange(ny) + off) * dy * 1000.0
    if nodes:
        ext = [-0.5 * dx * 1000.0, b.width * 1000.0 + 0.5 * dx * 1000.0, -0.5 * dy * 1000.0, b.height * 1000.0 + 0.5 * dy * 1000.0]
    else:
        ext = [0.0, b.width * 1000.0, 0.0, b.height * 1000.0]
    return xs, ys, ext


@dataclass
class MapView:
    """!
    @brief How a field map is drawn: the mode of the View combo and its settings (display only, the solver result is never touched).
    @details `mode` "current" is the map exactly as it always was (the cells as solved, nearest neighbour). "smooth" interpolates the cells bicubically
             (cosmetic: the data below the cell do not exist). "terrain" lights the upsampled field as a gentle relief (soft light, flat ground keeps the colours of the bar) and draws
             contour lines every `contour_step`, labelled every second one. `show_copper` (any mode) draws the copper of the layer, grey on a darker
             laminate, under the field, which then has `opacity`.
    """
    mode: str = "current"                       # One of VIEW_MODES
    contour_step: float = 5.0                   # Distance between contour lines in the unit of the field (K); 0 or less picks a round step by itself
    show_copper: bool = False                   # Draw an underlay (the copper of the layer, or the image) under the field
    underlay: str = "copper"                    # What goes under the field when show_copper is on: "copper" or "image"
    image: object = None                        # UnderlayImage of the project's background image (used by underlay "image")
    opacity: float = 0.7                        # Opacity of the field over the copper when show_copper is on (0 to 1)
    copper_rgb: tuple = (0.75, 0.76, 0.79)      # Colour of the copper under the map (the GUI passes the theme token)
    laminate_rgb: tuple = (0.30, 0.30, 0.30)    # Colour of the bare laminate under the map
    contour_color: str = "#ffffff"              # Colour of the contour lines
    cache: dict = dc_field(default_factory=dict)  # {layer: copper image}; the owner keeps it as long as the problem is the same


@dataclass(eq=False)
class UnderlayImage:
    """!
    @brief The background image of a project as a picture for the underlay of a map (display only).
    @details `rgba` has the rows of the file (row 0 at the top), like the editor; the placement is the one of the editor: the image covers
             x_mm .. x_mm + w_mm and y_mm .. y_mm + h_mm of the board, y upwards. Compared by identity (`eq=False`): the field-wise equality of a
             dataclass would compare the pixel arrays and raise (the truth value of an array), which broke the refresh of the controls when the image moved.
    """
    rgba: object                                # uint8 array (rows, cols, 4), row 0 at the top
    x_mm: float = 0.0                           # Left edge on the board in mm
    y_mm: float = 0.0                           # Bottom edge on the board in mm
    w_mm: float = 1.0                           # Width in mm
    h_mm: float = 1.0                           # Height in mm


def copper_image(problem, layer, max_px=COPPER_IMAGE_PIXELS):
    """!
    @brief The copper of one layer as a picture for the copper under the map: the imported mask of the layer if it has one, else the zones.
    @details Rows run from the bottom of the board, like the field maps. An imported mask (rows from the top) is reduced by a whole factor so its
             longest side is at most `max_px` (block mean, the part of a block left over at the far edge is dropped); zones are rasterised with
             `geometry.zone_fill` on at most `max_px` cells along the longest side (2 x 2 samples per cell), so the hatch fill of a zone shows as grey.
    @param problem The Problem.
    @param layer 0-based copper layer.
    @param max_px Longest side of the picture in pixels.
    @return float32 array (ny, nx) with the copper fraction 0 to 1 (all zero for a layer without copper).
    """
    from . import copper                                    # Local import: copper.py reads the model, plots.py is imported first by the CLI

    src = copper.CopperSource.of(problem)
    if src is not None and layer in src.entries:
        cov = src.raster(layer)
        f = max(1, int(math.ceil(max(cov.shape) / float(max_px))))
        r, c = (cov.shape[0] // f) * f, (cov.shape[1] // f) * f
        if f > 1 and r > 0 and c > 0:
            cov = (cov[:r, :c].reshape(r // f, f, c // f, f).sum(axis=(1, 3), dtype=np.uint32) // (f * f)).astype(np.uint8)
        return np.ascontiguousarray(cov[::-1], dtype=np.float32) / np.float32(255.0)
    b = problem.board
    step = max(b.width, b.height) / float(max_px)
    nx, ny = max(1, int(round(b.width / step))), max(1, int(round(b.height / step)))
    return zone_fill(problem.zones, b.layers, nx, ny, b.width / nx, b.height / ny, samples=2)[layer].astype(np.float32)


def _nice_step(span, target=8):
    """!
    @brief A round contour step (1, 2, 5 or 10 times a power of ten) that gives about `target` lines over `span`.
    @param span Range of the field (largest minus smallest value).
    @param target Wanted number of lines.
    @return Step in the unit of the field (1.0 when the span is not positive).
    """
    if not np.isfinite(span) or span <= 0:
        return 1.0
    raw = span / target
    mag = 10.0 ** math.floor(math.log10(raw))
    return min((m * mag for m in (1, 2, 5, 10) if m * mag >= raw), default=raw)


def _upsampled(field, ext, factor_max=4):
    """!
    @brief The field resampled on a finer lattice (cubic spline) for the relief and the contour lines, with its cell-centre coordinates.
    @details NaN samples (cells off an outline) are filled with the nearest value before the spline, so they do not spread. The spline runs in grid
             mode: the k x k pixels of a cell sit inside that cell (the default mode of `ndimage.zoom` aligns the corner samples, which stretched the
             picture by up to 0.375 of a cell at the board edges against the outlines and the hotspot contour).
    @param field Array (ny, nx), NaN allowed.
    @param ext Image extent [x0, x1, y0, y1] in mm.
    @param factor_max Largest upsampling factor (the factor shrinks so that the result has at most UPSAMPLE_PIXELS pixels).
    @return Tuple (z, filled, xs, ys): z of shape (ny*k, nx*k) with NaN where the source cell was NaN, `filled` the same without NaN (the nearest
            value off the board, for the shading), both kept inside the range of the field, and the coordinates of the columns and rows in mm.
    """
    ny, nx = field.shape
    k = int(max(1, min(factor_max, math.sqrt(UPSAMPLE_PIXELS / max(1, nx * ny)))))
    bad = np.isnan(field)
    if bad.all():
        z = np.full((ny * k, nx * k), np.nan)
        filled = np.zeros_like(z)
    else:
        src = field
        if bad.any():
            idx = ndimage.distance_transform_edt(bad, return_distances=False, return_indices=True)
            src = field[tuple(idx)]
        if k > 1:
            filled = ndimage.zoom(src, k, order=3, mode="nearest", grid_mode=True)
        else:
            filled = np.array(src, dtype=float)
        filled = np.clip(filled, np.nanmin(field), np.nanmax(field))        # The spline overshoots the cell values a little: keep the range
        z = filled
        if bad.any():
            z = np.where(np.repeat(np.repeat(bad, k, axis=0), k, axis=1), np.nan, filled)   # Each blank cell blanks its own k x k pixels
    xs = ext[0] + (np.arange(z.shape[1]) + 0.5) * (ext[1] - ext[0]) / z.shape[1]
    ys = ext[2] + (np.arange(z.shape[0]) + 0.5) * (ext[3] - ext[2]) / z.shape[0]
    return z, filled, xs, ys


def _relief_intensity(z, ext):
    """!
    @brief The illumination of the field seen as a relief, 0.5 on flat ground, for the soft-light blend of the Terrain view.
    @details The height is the field scaled to TERRAIN_RELIEF of the longest side of the picture over its whole range, so the relief looks the same
             whatever the unit, the range or the size of the board (Matplotlib's `LightSource.shade` rescales the illumination of every picture to
             0..1 by its own extremes: flat ground then moved away from 0.5 and the colours left the colour bar, and a ripple of a hundredth of a
             kelvin on a plateau became a pattern). The light comes from the upper left at 45 degrees; the change of illumination against flat
             ground, times TERRAIN_STRENGTH, is added to 0.5 and clipped.
    @param z Array (ny, nx) without NaN, rows from the bottom.
    @param ext Extent [x0, x1, y0, y1] of the picture in mm.
    @return Array (ny, nx) of intensities in [0, 1].
    """
    lo, hi = float(np.min(z)), float(np.max(z))
    if not hi > lo or min(z.shape) < 2:
        return np.full(z.shape, 0.5)
    w, h = ext[1] - ext[0], ext[3] - ext[2]
    height = (z - lo) / (hi - lo) * TERRAIN_RELIEF * max(w, h)
    gy, gx = np.gradient(height, h / z.shape[0], w / z.shape[1])            # Rows run upwards (origin lower)
    alt = math.radians(45.0)
    lx, ly, lz = -math.cos(alt) * math.sqrt(0.5), math.cos(alt) * math.sqrt(0.5), math.sin(alt)   # Towards the upper left
    lit = (-gx * lx - gy * ly + lz) / np.sqrt(1.0 + gx * gx + gy * gy)
    return np.clip(0.5 + TERRAIN_STRENGTH * (lit - lz), 0.0, 1.0)


def _clip_to_board(artist, ax, problem):
    """!
    @brief Clip an artist (image or contour set) to the outline of the board, so a smooth picture ends on the outline and not on a cell.
    @param artist Matplotlib artist.
    @param ax Its axis (coordinates in mm).
    @param problem The Problem that gives the frame of the field (no clipping without an outline).
    @return None.
    """
    if problem.board.has_outline():
        artist.set_clip_path(MplPolygon(np.asarray(problem.board.outline) * 1000.0, closed=True, transform=ax.transData))


def _contour_lines(ax, z, xs, ys, view, thin=False):
    """!
    @brief Contour lines every `view.contour_step`, those at a multiple of twice the step thicker and labelled.
    @param ax Matplotlib axis.
    @param z Array (len(ys), len(xs)) of the upsampled field.
    @param xs Column coordinates in mm.
    @param ys Row coordinates in mm.
    @param view MapView (step and colour).
    @param thin If True draw the lines a little lighter (over the copper).
    @return None.
    """
    if np.isnan(z).all():
        return
    lo, hi = float(np.nanmin(z)), float(np.nanmax(z))
    if not hi > lo:
        return
    step = view.contour_step if view.contour_step and view.contour_step > 0 else _nice_step(hi - lo)
    step = max(step, (hi - lo) / MAX_CONTOURS)                   # A tiny step on a wide range would draw hundreds of lines
    levels = np.arange(math.ceil(lo / step) * step, hi, step)
    if len(levels) == 0:
        return
    halo = [patheffects.withStroke(linewidth=1.6, foreground="black", alpha=0.35)]   # A thin dark edge: white lines stay visible on the hot (white) end of a map
    minor = ax.contour(xs, ys, z, levels=levels, colors=view.contour_color, linewidths=0.4 if thin else 0.5, alpha=0.75)
    minor.set_path_effects(halo)
    # Every second line is thicker and carries its value (the multiples of twice the step)
    major = np.array([lv for lv in levels if int(round(lv / step)) % 2 == 0])
    if len(major):
        cs = ax.contour(xs, ys, z, levels=major, colors=view.contour_color, linewidths=0.9)
        cs.set_path_effects(halo)
        for t in ax.clabel(cs, fmt="%g", fontsize=6.5, inline=True):
            t.set_path_effects([patheffects.withStroke(linewidth=2.0, foreground="black", alpha=0.8)])


def _draw_map(ax, field, problem, dx, dy, layer, cmap, vmin, vmax, view, solved_view=False):
    """!
    @brief Paint a field on an axis in the mode of `view` and return the object for the colour bar.
    @details "current" is the original `imshow` call, argument for argument. The other modes only add: a bicubic image, a shaded relief with
             contour lines, or the field at `view.opacity` over the copper of the layer. No mode changes the data or the colour limits.
    @param ax Matplotlib axis (coordinates in mm).
    @param field Array (ny, nx) already blanked off the outline.
    @param problem The Problem that gives the frame of the field (the rectangle as solved for a LPTN or Analytic result on an outline).
    @param dx Cell width in metres.
    @param dy Cell height in metres.
    @param layer 0-based layer (copper under the map).
    @param cmap Colormap name.
    @param vmin Lower colour limit (None: smallest value).
    @param vmax Upper colour limit (None: largest value).
    @param view MapView or None (None is "current").
    @param solved_view True when the frame is the equivalent rectangle: the copper is then not drawn there (masks and zones are on the real board).
    @return The AxesImage or ScalarMappable to give to `Figure.colorbar`.
    """
    xs, ys, ext = _field_axes(field, problem, dx, dy)
    lo = np.nanmin(field) if vmin is None else vmin
    hi = np.nanmax(field) if vmax is None else vmax
    mode = "current" if view is None else view.mode
    copper_on = view is not None and view.show_copper
    if mode == "current" and not copper_on:
        return ax.imshow(field, origin="lower", cmap=cmap, extent=ext, vmin=lo, vmax=hi)
    alpha = float(view.opacity) if copper_on else None
    if copper_on:
        _draw_underlay(ax, problem, layer, view, solved_view)
    norm = Normalize(lo, hi)
    # The colour bar shows the colours of the map at full opacity (an image drawn with alpha gave a faded bar, different on the two themes)
    mappable = ScalarMappable(norm, cmap)
    if mode == "current":
        ax.imshow(field, origin="lower", cmap=cmap, extent=ext, vmin=lo, vmax=hi, alpha=alpha)
        return mappable
    if mode == "smooth":
        smooth_src = field
        if problem.board.has_outline() and np.isnan(field).any() and not np.isnan(field).all():
            # A NaN cell eats the bicubic kernel of its neighbours (a 1.5-cell blank band along the outline): fill with the nearest value, clip to the outline
            idx = ndimage.distance_transform_edt(np.isnan(field), return_distances=False, return_indices=True)
            smooth_src = field[tuple(idx)]
        im = ax.imshow(smooth_src, origin="lower", cmap=cmap, extent=ext, vmin=lo, vmax=hi, interpolation="bicubic", interpolation_stage="data", alpha=alpha)
        _clip_to_board(im, ax, problem)
        return im if alpha is None else mappable
    z, filled, zx, zy = _upsampled(field, ext)
    # Terrain: the colours of the bar lit as a relief (soft light: flat ground keeps its colour), drawn from the gap-free field and clipped to the outline
    rgba = mappable.to_rgba(filled).astype(np.float32)                    # float32: the picture can have 1.5 million pixels per layer
    shade = _relief_intensity(filled, ext)[..., None].astype(np.float32)
    rgb = rgba[..., :3]
    rgba[..., :3] = np.clip(2.0 * shade * rgb + rgb * rgb * (1.0 - 2.0 * shade), 0.0, 1.0)
    rgba[..., 3] = 1.0 if alpha is None else alpha
    if np.isnan(z).all():
        rgba[..., 3] = 0.0
    im = ax.imshow(rgba, origin="lower", extent=ext, interpolation="bilinear")
    _clip_to_board(im, ax, problem)
    _contour_lines(ax, z, zx, zy, view, thin=copper_on)
    return mappable


def _draw_underlay(ax, problem, layer, view, solved_view):
    """!
    @brief Draw what goes under the map: the copper of the layer, or the project's image when `view.underlay` is "image" and an image is set.
    @param ax Matplotlib axis (coordinates in mm).
    @param problem The Problem.
    @param layer 0-based layer.
    @param view MapView.
    @param solved_view True for the equivalent rectangle of a LPTN or Analytic result on an outline.
    @return None.
    """
    if view.underlay == "image" and view.image is not None:
        _draw_image(ax, problem, view, solved_view)
    else:
        _draw_copper(ax, problem, layer, view, solved_view)


def _draw_image(ax, problem, view, solved_view):
    """!
    @brief Draw the background image of the project under a map, at the place and size it has in the editor, on a laminate-coloured board.
    @details The rows are flipped once (the maps run from the bottom of the board) and kept in `view.cache["image"]`, so a redraw or the next
             frame of an animation does not convert it again. The axes limits are set by the caller, so an image larger than the board is cut, and on a board
             with an outline the laminate and the image are clipped to the outline (as the copper underlay).
    @param ax Matplotlib axis (coordinates in mm).
    @param problem The Problem.
    @param view MapView (the image, the laminate colour and the cache).
    @param solved_view True for the equivalent rectangle: the image is on the real board, so only the laminate and a note are drawn.
    @return None.
    """
    b = problem.board
    box = [0.0, b.width * 1000.0, 0.0, b.height * 1000.0]
    base = np.zeros((1, 1, 4), np.float32)
    base[0, 0] = (*view.laminate_rgb, 1.0)
    lam = ax.imshow(base, origin="lower", extent=box, interpolation="nearest")
    if solved_view:
        ax.text(0.01, 0.01, "image not drawn on the solved rectangle", transform=ax.transAxes, fontsize=6, color=view.contour_color, va="bottom", zorder=6)
        return
    img = view.image
    arr = view.cache.get("image")
    if arr is None:
        arr = view.cache["image"] = np.ascontiguousarray(np.asarray(img.rgba)[::-1])
    im = ax.imshow(arr, origin="lower", extent=[img.x_mm, img.x_mm + img.w_mm, img.y_mm, img.y_mm + img.h_mm], interpolation="antialiased")
    # Nothing is drawn where there is no board, as with the copper underlay (the editor shows the whole image, for tracing)
    _clip_to_board(lam, ax, problem)
    _clip_to_board(im, ax, problem)


def _draw_copper(ax, problem, layer, view, solved_view):
    """!
    @brief Draw the copper of a layer (grey) on a darker laminate as the background of a map.
    @param ax Matplotlib axis (coordinates in mm).
    @param problem The Problem.
    @param layer 0-based layer.
    @param view MapView (colours and the picture cache).
    @param solved_view True for the equivalent rectangle of a LPTN or Analytic result on an outline: plain laminate and a note.
    @return None.
    """
    b = problem.board
    box = [0.0, b.width * 1000.0, 0.0, b.height * 1000.0]
    if solved_view:
        base = np.zeros((1, 1, 4), np.float32)
        base[0, 0] = (*view.laminate_rgb, 1.0)
        ax.text(0.01, 0.01, "copper not drawn on the solved rectangle", transform=ax.transAxes, fontsize=6, color=view.contour_color, va="bottom", zorder=6)
    else:
        cov = view.cache.get(layer)
        if cov is None:
            cov = view.cache[layer] = copper_image(problem, layer)
        c = np.clip(cov, 0.0, 1.0)[..., None]
        base = np.empty(cov.shape + (4,), dtype=np.float32)
        base[..., :3] = np.asarray(view.laminate_rgb, np.float32) * (1 - c) + np.asarray(view.copper_rgb, np.float32) * c
        base[..., 3] = 1.0
        if b.has_outline():                                         # Nothing is drawn where there is no board
            X, Y = np.meshgrid((np.arange(cov.shape[1]) + 0.5) * b.width / cov.shape[1], (np.arange(cov.shape[0]) + 0.5) * b.height / cov.shape[0])
            base[..., 3] = points_in_polygon(X, Y, b.outline)
    ax.imshow(base, origin="lower", extent=box, interpolation="nearest")


COLUMN_LABEL = "Temperature, column mean (°C)"   # Colour-bar and axis name of every map and graph of the solved value, one per copper layer (the surface read-out has its own name)


@_with_engineering_ticks
def draw_field(fig, field, problem, dx, dy, title="", cmap="inferno", vmin=None, vmax=None,
               layer=0, outline=True, marker=None, hotspot=None, label="Temperature (°C)", equivalent_scale=None, equivalent_color="#ffb000", view=None, extremes=False):
    """!
    @brief Draw one layer of a scalar field over the board, with outlines and a colour bar.
    @param fig Target Figure (cleared first).
    @param field Array (ny, nx) of the layer to show.
    @param problem The Problem (board size and outlines).
    @param dx Cell width in metres.
    @param dy Cell height in metres.
    @param title Axes title.
    @param cmap Matplotlib colormap name.
    @param vmin Lower colour limit (default: field minimum).
    @param vmax Upper colour limit (default: field maximum).
    @param layer 0-based layer used for the outlines.
    @param outline If True draw zones, heaters, heatsinks and vias.
    @param marker Optional (x_m, y_m) of a marker, for example the hottest point.
    @param hotspot Optional temperature; the contour at that level is drawn in magenta.
    @param label Colour bar label.
    @param equivalent_scale Scale s of the equivalent rectangle (`SteadyResult.equivalent_scale`) of a LPTN or Analytic result on a board with
           an outline: the field is drawn as solved, on the rectangle of the same area with its parts, the rectangle dashed and the real outline
           dotted, with a legend; None (or a board without an outline) draws the field stretched onto the real box as usual.
    @param equivalent_color Colour of that dashed line.
    @param view Optional MapView (Smooth, Terrain, copper under the map); None or mode "current" without copper is the original picture.
    @param extremes If True mark the hottest (red ring) and the coolest (blue ring) of the map, as the map on the board does (for temperature maps; a gradient map
           has no coolest point worth marking). The coolest is the coolest sample of the field as drawn; the hottest is `marker` when given (the point where the model
           reports its Tmax) and the hottest sample of the field otherwise.
    @return The axes; its attribute `extreme_marks` holds the dict of `analysis.extreme_points` for the two rings (tmax, tmin and their points), or None when
            nothing was marked.
    """
    fig.clear()
    ax = fig.add_subplot(111)
    b = problem.board
    real = problem
    solved_view = equivalent_scale is not None and b.has_outline()
    if solved_view:
        problem, dx, dy = _solved_view(problem, dx, dy, equivalent_scale)   # One frame: the solved field, its parts and its edge
        if marker is not None:
            marker = (marker[0] * equivalent_scale, marker[1] * equivalent_scale)
    field = _off_board(field, problem, dx, dy)
    xs, ys, ext = _field_axes(field, problem, dx, dy)
    im = _draw_map(ax, field, problem, dx, dy, layer, cmap, vmin, vmax, view, solved_view)
    if hotspot is not None and np.nanmax(field) > hotspot > np.nanmin(field):
        ax.contour(xs, ys, field, levels=[hotspot], colors="#ff00cc", linewidths=1.2)
    if outline:
        _outline(ax, problem, layer)
    ax.extreme_marks = None                     # What the rings mark (read by the Results title, so that the numbers it quotes are the ringed ones)
    if extremes:
        ax.extreme_marks = _mark_extremes(ax, field, problem, dx, dy, None if marker is None else (marker[0] * 1000.0, marker[1] * 1000.0))
    elif marker is not None:
        ax.plot(marker[0] * 1000, marker[1] * 1000, "c+", ms=12, mew=1.5)
    if solved_view:
        lines = _equivalent_lines(ax, real, problem, equivalent_color)
        fig.legend(handles=lines, loc="outside lower center", fontsize=7, ncols=1, framealpha=0.7)
    ax.set_xlim(0, b.width * 1000)
    ax.set_ylim(0, b.height * 1000)
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_aspect("equal")
    ax.set_title(title, fontsize=10)
    fig.colorbar(im, ax=ax, label=label, shrink=0.85)
    return ax


@_with_engineering_ticks
def draw_block(fig, result, problem, face, cmap="inferno"):
    """!
    @brief Temperature of the metal block of one face (where there is no block the board map is not shown).
    @param fig Target Figure (cleared first).
    @param result A SteadyResult with block temperatures (FVM or FDM).
    @param problem The Problem.
    @param face 0 for the block on the top face, 1 for the bottom face.
    @param cmap Colormap name.
    """
    tag = "top" if face == 0 else "bottom"
    names = [k for k in ("block_top_max", "block_bottom_max") if k in result.extras]
    which = [k.split("_")[1] for k in names].index(tag) if f"block_{tag}_max" in result.extras else None
    fig.clear()
    ax = fig.add_subplot(111)
    if which is None:
        ax.text(0.5, 0.5, "This model has no metal block", ha="center", va="center", transform=ax.transAxes)
        return
    field = np.where(result.arrays["block_cov"][which] > 0, result.arrays["block_T"][which], np.nan)
    draw_field(fig, field, problem, result.dx, result.dy, cmap=cmap, layer=0 if face == 0 else problem.board.layers - 1,
               title=f"{model_label(result.model)} - metal block ({tag} face): mean {result.extras[f'block_{tag}_mean']:.1f} °C, "
                     f"max {result.extras[f'block_{tag}_max']:.1f} °C", label="Block temperature (°C)")


@_with_engineering_ticks
def draw_surface(fig, result, problem, face, cmap="inferno"):
    """!
    @brief Temperature of the outer face of the copper (the surface read-out), beside the layer mean (the column) that every other map shows.
    @param fig Target Figure (cleared first).
    @param result A SteadyResult; every steady FVM, FDM, Analytic, 3D solid and FEM result holds arrays["T_surface"] (no thickness threshold).
    @param problem The Problem.
    @param face 0 for the top face of layer 1, 1 for the bottom face of the last layer.
    @param cmap Colormap name.
    """
    fig.clear()
    ax = fig.add_subplot(111)
    if "T_surface" not in result.arrays or not np.isfinite(result.arrays["T_surface"][face]).any():
        ax.text(0.5, 0.5, "This model has no surface read-out", ha="center", va="center", transform=ax.transAxes)
        return
    tag = "top" if face == 0 else "bottom"
    if face == 1 and problem.board.layers == 1:
        tag = "bottom of the copper, on the laminate"     # A one-layer board: the lower face of its copper is the interface with the laminate, not the board's bottom face
    layer = 0 if face == 0 else problem.board.layers - 1
    field = result.arrays["T_surface"][face]
    upper = bool(np.asarray(result.arrays["T_surface_flag"])[face].any())
    rise = max(result.t_max - result.ambient, 1e-9)
    col = float(np.nanmax(result.T[layer]))                    # The column of the layer that owns the face, not the board maximum
    diff = float(np.nanmax(field)) - col
    # Thin copper: the difference is milli-kelvin and the title says so with enough digits to show it is present (decision: no hidden threshold);
    # two lines, because one line was cut at both sides in the exported 6.4 x 4.8 inch picture (review)
    ax = draw_field(fig, field, problem, result.dx, result.dy, cmap=cmap, layer=layer, label="Surface temperature, " + thickness.surface_kind(result, face) + " (°C)",
                    title=f"{model_label(result.model)} - surface ({tag}), {thickness.surface_kind(result, face) + (', upper side' if upper and thickness.surface_kind(result, face) == 'estimate' else '')}   max {np.nanmax(field):.1f} °C\n"
                          f"(column max {col:.1f} °C, {signed_fixed(diff, 3)} K, {signed_fixed(100 * diff / rise, 2)} % of the rise)")
    face_peak = result.arrays.get("face_peak")
    if face_peak is not None and float(np.nanmax(face_peak[layer])) > 0:
        # The trap of the patterned thin copper: over bare laminate under a source the surface includes the rise across the laminate, which the column node does not
        ax.text(0.01, 0.01, "difference includes the rise across bare laminate under a source (copper absent)", transform=ax.transAxes, fontsize=6,
                color="white", va="bottom", zorder=7, bbox={"facecolor": "black", "alpha": 0.5, "pad": 1.5, "edgecolor": "none"})


DIFFERENCE_CMAP = "RdBu_r"      # Diverging, centred on zero by symmetric limits: red where the model is above the reference, blue where it is below


@_with_engineering_ticks
def draw_difference(fig, diff, problem):
    """!
    @brief The Difference view: the field of (model - reference) in K, on the grid of the reference, with a diverging scale centred on zero.
    @details The two ringed points are the largest (red) and the smallest (blue) difference; the title names both models and the read-out they share, and
             quotes the maximum, the minimum and the RMS difference with their positions. The colour limits are symmetric (plus and minus the largest absolute
             difference), so that white is zero whatever the data.
    @param fig Target Figure (cleared first).
    @param diff A `compare.DifferenceField`.
    @param problem The Problem.
    @return The axes.
    """
    ref_name, name = model_label(diff.reference), model_label(diff.model)
    what = readout_name(diff.readout, diff.layer, diff.face)
    lines = [f"{name} − {ref_name}, {what} (K)",
             f"max {signed_fixed(diff.maximum, 2)} K at ({diff.where_max[0]:.1f}, {diff.where_max[1]:.1f}) mm",
             f"min {signed_fixed(diff.minimum, 2)} K at ({diff.where_min[0]:.1f}, {diff.where_min[1]:.1f}) mm   RMS {diff.rms:.2f} K"]
    if diff.resampled:
        lines.append(f"({name} was interpolated onto the {ref_name} grid)")          # A copied or saved figure keeps the caveat
    ax = draw_field(fig, diff.values, problem, diff.dx, diff.dy, cmap=DIFFERENCE_CMAP, vmin=-diff.limit, vmax=diff.limit, layer=diff.layer,
                    label=f"{name} − {ref_name} (K)", title="", extremes=True)
    # A figure title, centred on the figure: a title centred on the axes ran over the colour bar and its label in a canvas of 300 px and narrower
    setattr(ax, _FIGURE_TITLE_ATTR, lines)
    _fit_figure_title(fig, lines)
    return ax


_FIGURE_TITLE_ATTR = "_pcbt_figure_title"   # Attribute of the axes of a Difference figure that holds the title lines to fit again when the canvas changes size


def _fit_figure_title(fig, lines):
    """!
    @brief Set the figure title (suptitle) of a Difference figure wrapped at its spaces to the width of the figure, in a size that shrinks in a very narrow figure.
    @details The title is centred on the figure, so it cannot run over the colour bar; each line is wrapped to the figure width (a number and its unit stay
             together, see `_wrapped`), and the constrained layout makes room for as many lines as result. `refit_texts` calls this again when the canvas is resized.
    @param fig Figure (its constrained layout, if any, is run at the next draw).
    @param lines The lines of the title (each is wrapped further only if it does not fit).
    """
    renderer = fig.canvas.get_renderer() if hasattr(fig.canvas, "get_renderer") else RendererAgg(int(fig.get_figwidth() * fig.dpi), int(fig.get_figheight() * fig.dpi), fig.dpi)
    logical = fig.get_figwidth() * fig.dpi / (getattr(fig.canvas, "device_pixel_ratio", 1.0) or 1.0)
    size = 9 if logical >= NARROW_FIGURE_PX else 8 if logical >= 0.65 * NARROW_FIGURE_PX else 7
    text = fig.suptitle("\n".join(lines), fontsize=size)
    room = max(fig.get_figwidth() * fig.dpi - 8.0, 40.0)
    text.set_text("\n".join(_wrapped(text, line, room, renderer) for line in lines))


@_with_engineering_ticks
def draw_fields(fig, result, problem, cmap="inferno", show_equivalent=True, equivalent_color="#ffb000", view=None, grid=False):
    """!
    @brief All layers side by side (or in a grid of two columns) with a shared colour scale.
    @param fig Target Figure (cleared first).
    @param result A SteadyResult with a field.
    @param problem The Problem.
    @param cmap Colormap name.
    @param show_equivalent If True and the result ran on the equivalent rectangle of an outline board (`result.equivalent_scale`), draw every
           layer as solved (the rectangle of the same area with its parts, dashed, the real outline dotted; one legend below the figure);
           False draws the field stretched onto the real box.
    @param equivalent_color Colour of that dashed line.
    @param view Optional MapView (Smooth, Terrain, copper under the maps); None draws the cells as solved.
    @param grid If True the layers are in a grid of two columns (2 x 2 for four layers) instead of one row.
    """
    fig.clear()
    b = problem.board
    real = problem
    s = result.equivalent_scale
    solved_view = show_equivalent and s is not None and b.has_outline()
    dx, dy = result.dx, result.dy
    if solved_view:
        problem, dx, dy = _solved_view(problem, dx, dy, s)                  # One frame for the field, the parts and the dashed edge
    T = np.stack([_off_board(t, problem, dx, dy) for t in result.T])
    L = T.shape[0]
    vmin, vmax = float(np.nanmin(T)), float(np.nanmax(T))
    if grid:
        ncol = 2 if L > 1 else 1
        flat = fig.subplots(int(math.ceil(L / ncol)), ncol, squeeze=False).ravel()
        for ax in flat[L:]:
            ax.set_visible(False)                                            # An odd layer count leaves one empty cell
        axes = flat[:L]
    else:
        ncol = L
        axes = fig.subplots(1, L, squeeze=False)[0]
    im, lines = None, None
    for l, ax in enumerate(axes):
        im = _draw_map(ax, T[l], problem, dx, dy, l, cmap, vmin, vmax, view, solved_view)
        ax.set_xlim(0, b.width * 1000)
        ax.set_ylim(0, b.height * 1000)
        _outline(ax, problem, l)
        loc = result.t_max_location
        hot = None                                                           # The layer of the model's Tmax keeps the model's point; the others compute theirs
        if loc is not None and int(loc[0]) == l:
            hot = (loc[1] * 1000.0 * (s if solved_view else 1.0), loc[2] * 1000.0 * (s if solved_view else 1.0))
        _mark_extremes(ax, T[l], problem, dx, dy, hot)                      # Every panel marks its own coolest sample
        if solved_view:
            lines = _equivalent_lines(ax, real, problem, equivalent_color)
        ax.set_title(f"Layer {l + 1}  (mean {result.layer_mean[l]:.1f} °C)", fontsize=9)
        ax.set_xlabel("x (mm)")
        ax.set_aspect("equal")
        if l % ncol == 0:
            ax.set_ylabel("y (mm)")
    fig.colorbar(im, ax=list(axes), label=COLUMN_LABEL, shrink=0.9)
    if lines:
        # One legend for the figure, below the maps: inside the first small axis it squeezed the layout of every layer
        fig.legend(handles=lines, loc="outside lower center", fontsize=7, ncols=1, framealpha=0.7)
    from .api import balance_text                    # Imported here: the API imports this module for its figures

    # The balance as in the Summary table: a percentage with a floor (the raw round-off, '-401.30E-15', read like a number to worry about)
    fig.suptitle(f"{model_label(result.model)} - column mean, all layers: Tmax {result.t_max:.1f} °C, Rθ {result.r_theta:.2f} K/W, "
                 f"power balance {balance_text(result.balance_error)}", fontsize=10)


CUT_COLOUR = "#ffb000"        # The amber of the alert token: the cut line on the plain board
THUMBNAIL_BOARD = "#2b2f36"   # Dark board face so that the white outlines of `_outline` read on it
PICTURES = ("off", "board", "map")      # What the cut picture shows: nothing, the board (with the underlay), or the board with the temperature map on top
INSET_W, INSET_H = 0.30, 0.40           # Size of the cut picture over the curves, as fractions of the axes (the board keeps its aspect inside)
INSET_TITLE = 0.06                      # Band over the picture for its title, as a fraction of the axes height
INSET_LOAD_TIE = 0.002                  # Corners whose shares of curve samples under the picture differ by less than this are equally empty (the first in order wins)
INSET_MIN_WIDTH_IN = 5.0                # Narrower figures (inches) keep the picture in a strip above the curves, as before the overlay


def _inset_region(corner):
    """!
    @brief The region of the axes that the cut picture covers in a corner.
    @param corner "ul", "ur", "ll" or "lr" (upper or lower, left or right).
    @return (x0, y0, w, h) in axes fractions of the picture itself; its title band (INSET_TITLE) sits over it, so an upper corner leaves room above.
    """
    x0 = 0.99 - INSET_W if corner[1] == "r" else 0.01
    y0 = 0.99 - INSET_TITLE - INSET_H if corner[0] == "u" else 0.07      # A lower corner stays clear of the x axis
    return x0, y0, INSET_W, INSET_H


def _inset_load(ax, curves, peak, corner):
    """!
    @brief How much of the curves, and whether the hottest sample, lies under the cut picture in a corner.
    @param ax Axes with its limits set.
    @param curves List of (x, y) arrays of the plotted curves, data units.
    @param peak (x, y) of the hottest sample of the reference curve, or None.
    @param corner "ul", "ur", "ll" or "lr".
    @return (share of all curve samples under the picture and its title 0..1, True when the hottest sample (3 % margin) is under it).
    """
    (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
    bx, by, bw, bh = _inset_region(corner)
    bh += INSET_TITLE
    inside = total = 0
    for x, y in curves:
        u, v = (np.asarray(x, float) - x0) / (x1 - x0), (np.asarray(y, float) - y0) / (y1 - y0)
        inside += int(np.sum((u > bx) & (u < bx + bw) & (v > by) & (v < by + bh)))
        total += len(u)
    ring = False
    if peak is not None:
        uk, vk = (peak[0] - x0) / (x1 - x0), (peak[1] - y0) / (y1 - y0)
        ring = bx - 0.03 < uk < bx + bw + 0.03 and by - 0.03 < vk < by + bh + 0.03
    return inside / max(total, 1), ring


def choose_inset_corner(ax, curves, peak):
    """!
    @brief The corner for the cut picture: the emptiest corner, the upper left whenever it is as empty as the best (within `INSET_LOAD_TIE` of the samples).
    @details Deterministic: the four corners are scored by the share of the curve samples under the picture (plus a large penalty when the hottest point is under it)
             and the lowest score wins, ties in the order upper left, upper right, lower left, lower right. The review replaced the earlier rule (the upper left up to 3 %
             of the samples, the other three corners only): on the example board it hid the rising flank of every curve (1.3 % of the samples, 2.2 % on an outline
             board) while the upper right was empty, and it could never come back to the upper left when every corner was loaded.
    @param ax Axes with its limits set (the curves are drawn).
    @param curves List of (x, y) arrays of the plotted curves, data units.
    @param peak (x, y) of the hottest sample of the reference curve, or None.
    @return "ul", "ur", "ll" or "lr".
    """
    order = ("ul", "ur", "ll", "lr")
    score = {}
    for c in order:
        sh, rg = _inset_load(ax, curves, peak, c)
        score[c] = sh + (10.0 if rg else 0.0)
    best = min(score.values())
    return next(c for c in order if score[c] <= best + INSET_LOAD_TIE)


def _cut_map_source(results, problem):
    """!
    @brief The result whose temperature map the cut picture may show, and why there is none when it cannot.
    @param results Dict {model: SteadyResult}.
    @param problem The Problem.
    @return (SteadyResult or None, note): the reference model (the finite-volume one when present) when its map is drawn as solved, else None and a short note
            (a LPTN or Analytic map of an outline board is stretched onto the box, which the board picture would contradict).
    """
    ref = results.get("fvm") or next(iter(results.values()))
    if ref.T is None:
        return None, ""
    if ref.equivalent_scale is not None and problem.board.has_outline():
        return None, "no map: equivalent rectangle"
    return ref, ""


def _draw_cut_picture(ax, problem, layer, axis, position_mm, picture="board", underlay=None, field_result=None, cmap="inferno", map_alpha=0.7, note=""):
    """!
    @brief The picture of the board with the cut line: the underlay and the temperature map of the layer under it, the elements of the layer and the line.
    @details The content is the one of the maps of the Results (a MapView from the shared Display state: copper or image under, the opacity of the map over it, the colour
             map): the board plain when there is nothing to show, the copper or image of the layer when an underlay is set, the temperature map on top when `picture`
             is "map". Cells off an outline are transparent. The cut line is white with a black halo over copper or a map (amber would vanish on a hot colour) and amber on
             the plain board. The aspect is fixed (equal) and the ticks are left out.
    @param ax Matplotlib axis (the inset over the curves, or the strip above them).
    @param problem The Problem.
    @param layer 0-based layer.
    @param axis "x" for a horizontal cut (a line at y = position), "y" for a vertical one.
    @param position_mm Position of the plotted row (axis "x") or column (axis "y") in mm.
    @param picture "board" or "map".
    @param underlay MapView with the copper or image settings (`show_copper`, `underlay`, `image`, colours, cache), or None for the plain board.
    @param field_result SteadyResult whose layer field is the map (picture "map"), or None.
    @param cmap Colour map name of the map.
    @param map_alpha Opacity 0 to 1 of the map when something is under it (opaque on the plain board).
    @param note Short note added to the title (why a map is not drawn).
    """
    b = problem.board
    w, h = b.width * 1000.0, b.height * 1000.0
    under = underlay is not None and underlay.show_copper and not note       # No underlay either when the map cannot be drawn as solved (plain board)
    if under:
        _draw_underlay(ax, problem, layer, underlay, False)
    else:
        ax.add_patch(MplPolygon(np.asarray(b.outline) * 1000.0 if b.has_outline() else [(0, 0), (w, 0), (w, h), (0, h)], closed=True, fc=THUMBNAIL_BOARD, ec="none", zorder=0.5))
    mapped = picture == "map" and field_result is not None
    if mapped:
        r = field_result
        field = _off_board(r.T[min(layer, r.T.shape[0] - 1)], problem, r.dx, r.dy)
        _xs, _ys, ext = _field_axes(field, problem, r.dx, r.dy)
        ax.imshow(field, origin="lower", cmap=cmap, extent=ext, vmin=np.nanmin(field), vmax=np.nanmax(field), alpha=map_alpha if under else None,
                  interpolation="nearest", zorder=1)       # Over the plain board patch (0.5), under the element outlines
    _outline(ax, problem, layer)                    # Compares layer indices only, so any layer (also one without elements) is safe
    xy = ([0, w], [position_mm, position_mm]) if axis == "x" else ([position_mm, position_mm], [0, h])
    if under or mapped:
        ax.plot(*xy, color="#000000", lw=3.4, solid_capstyle="butt")       # The black halo under the white line
        ax.plot(*xy, color="#ffffff", lw=1.5, solid_capstyle="butt")
    else:
        ax.plot(*xy, color=CUT_COLOUR, lw=1.6)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title(f"Layer {layer + 1}" + (f" ({note})" if note else ""), fontsize=7, pad=2)


def profile_has_strip(fig):
    """!
    @brief Whether the Profiles figure puts the cut picture in a strip above the curves (True) or as an inset over them (False).
    @param fig Matplotlib Figure.
    @return bool, True when the figure is narrower than INSET_MIN_WIDTH_IN inches.
    """
    return fig.get_figwidth() < INSET_MIN_WIDTH_IN


NARROW_FIGURE_PX = 300.0     # Figures narrower than this (logical pixels) get a title centred on the figure and smaller type
_FIT_ATTR = "_pcbt_text_fit"  # Attribute of an axes that holds the title lines and the y label to fit again when the canvas changes size (`refit_texts`)


def _wrapped(artist, text, budget_px, renderer, vertical=False):
    """!
    @brief Break a text at its spaces into the fewest lines that each fit in a width.
    @details A number and its unit ("40.0 mm)") are one word, so a unit never starts a line on its own; a text that fits whole costs one measurement.
    @param artist Matplotlib Text whose font and rotation measure the text (its text is changed while measuring).
    @param text One paragraph, no line breaks.
    @param budget_px Largest extent of a line along the reading direction, in figure pixels.
    @param renderer Renderer that measures the text.
    @param vertical True for a rotated text (the extent that counts is its height).
    @return str The text with "\\n" at the breaks; a word longer than the budget stays whole.
    """
    def extent(candidate):
        artist.set_text(candidate)
        box = artist.get_window_extent(renderer)
        return box.height if vertical else box.width
    if extent(text) <= budget_px:
        return text                                     # The usual case in a wide figure: no word-by-word measuring
    lines, line = [], ""
    for word in re.split(r" (?!mm\b)", text):          # Review: the greedy break left "mm)" alone on a third line at 900 x 700
        trial = f"{line} {word}" if line else word
        if line and extent(trial) > budget_px:
            lines.append(line.rstrip())                 # A run of spaces in the text ("mm   RMS") must not leave spaces at the end of a line, which shifts a centred line
            line = word
        else:
            line = trial
    lines.append(line)
    return "\n".join(lines)


def _fit_title_and_ylabel(fig, ax, title_lines, ylabel):
    """!
    @brief Set the title (one or two given lines) and the y label of a curves axes so that both lie inside the figure, wrapping them at their spaces where they would not.
    @details The title is centred on the axes, not on the figure, and the label runs along the axes: the room is measured after a layout pass (constrained layout
             when the figure has it) with a short stand-in label, because the real label must not move the axes while it is measured. The words are never changed.
             When nothing has to be wrapped one pass is enough (the label is one line, as thick as the stand-in); otherwise the passes repeat until the texts
             stop changing (at most three), since a wrapped label is thicker and moves the axes. In a figure narrower than NARROW_FIGURE_PX the title is centred
             on the figure through a transform whose x is a figure fraction, so a later layout (the draw, a legend) cannot shift it off the figure.
             Call it after everything else of the figure is drawn (legend, cut picture, tick format): they move the axes too. The texts are kept on the axes so that
             `refit_texts` fits them again when the canvas changes size.
    @param fig Figure of the axes.
    @param ax Axes with the curves.
    @param title_lines The lines of the title (the second one is a note); each is wrapped further only if it does not fit.
    @param ylabel Y axis label.
    """
    setattr(ax, _FIT_ATTR, (list(title_lines), ylabel))
    renderer = fig.canvas.get_renderer() if hasattr(fig.canvas, "get_renderer") else RendererAgg(int(fig.get_figwidth() * fig.dpi), int(fig.get_figheight() * fig.dpi), fig.dpi)
    ax.set_ylabel(ylabel.split(",")[0])                    # Short stand-in: the layout reserves the room of a label of this width
    engine = fig.get_layout_engine()
    width_px, height_px = fig.get_figwidth() * fig.dpi, fig.get_figheight() * fig.dpi
    # The thresholds are logical pixels: a Qt canvas on a high-density screen has fig.dpi times its pixel ratio (the type grows with it, so the measures agree)
    logical = width_px / (getattr(fig.canvas, "device_pixel_ratio", 1.0) or 1.0)
    narrow = logical < NARROW_FIGURE_PX
    size = 10 if not narrow else 9 if logical >= 0.65 * NARROW_FIGURE_PX else 8     # Smaller type in a narrow figure: fewer lines
    ax.yaxis.label.set_fontsize(size if narrow else matplotlib.rcParams["axes.labelsize"])

    def place_title(text):
        # set_title resets the transform of the title (Axes._set_title_offset_trans), so the narrow one is put back after each call
        ax.set_title(text, fontsize=size)
        if narrow:
            # Too little room for a title centred on the axes: centred on the figure (x a figure fraction, y the axes' own, as Matplotlib places titles)
            ax.title.set_transform(transforms.blended_transform_factory(fig.transFigure, ax.transAxes) + ax.titleOffsetTrans)
    place_title("\n".join(title_lines))
    previous = None
    for _ in range(3):
        if engine is not None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")            # A collapsed figure only warns that nothing was applied
                engine.execute(fig)
        box = ax.get_position()
        centre = 0.5 * (box.x0 + box.x1) * width_px
        # The title must fit on the nearer side of its centre: the figure's in a narrow figure, the axes' otherwise
        room = width_px - 8.0 if narrow else 2.0 * (min(centre, width_px - centre) - 6.0)
        title = "\n".join(_wrapped(ax.title, line, max(room, 40.0), renderer) for line in title_lines)
        place_title(title)
        middle = 0.5 * (box.y0 + box.y1) * height_px
        room_y = 2.0 * (min(middle, height_px - middle) - 6.0)     # The label is centred on the axes along its height
        label = _wrapped(ax.yaxis.label, ylabel, max(room_y, 40.0), renderer, vertical=True)
        ax.set_ylabel(label)
        if (title, label) == previous or (previous is None and "\n" not in label and title == "\n".join(title_lines)):
            break                                          # Settled (or nothing wrapped: the axes do not move from the stand-in layout)
        previous = (title, label)


def refit_texts(fig):
    """!
    @brief Fit again the title and the y label of every axes of a figure drawn by `draw_profile`, and the title of a figure drawn by `draw_difference`, for the present size of its canvas.
    @details The wrapping is measured for one size; a window resized after the draw kept the old wrapping and the title could be cut again (review: drawn at
             1600 x 1000, then shrunk to 800 x 600, its left edge at -11 px). The Results tab calls this when its canvas is resized.
    @param fig Figure.
    @return bool True when the figure had texts to fit.
    """
    found = False
    for ax in fig.axes:
        spec = getattr(ax, _FIT_ATTR, None)
        if spec is not None:
            _fit_title_and_ylabel(fig, ax, *spec)
            found = True
        lines = getattr(ax, _FIGURE_TITLE_ATTR, None)
        if lines is not None:                                  # The Difference figure's title
            _fit_figure_title(fig, lines)
            found = True
    return found


@_with_engineering_ticks
def draw_profile(fig, results, problem, layer=0, axis="x", position_mm=None, picture="map", underlay=None, map_alpha=0.7, cmap=CMAPS[0]):
    """!
    @brief Temperature along a line through the board for every model, with a picture of the board over the curves that shows where the line lies.
    @details The picture is an opaque inset inside the axes (so a saved PNG and the command line have it too): the corner with the fewest curve samples and not over
             the hottest point, the upper left when it is as empty as the best (`choose_inset_corner`); the legend goes to the emptiest other corner (never `best`). It
             shows what the Results maps show (`underlay` and the temperature map of the reference model with `map_alpha` and `cmap`); see `_draw_cut_picture`.
             In a figure narrower than 5 in the picture sits in a strip above the curves, as before. The curve of each model is the nearest cell row
             (column) to the asked position, so the line and the title quote the position of the row actually plotted for the reference model, not the asked value.
    @param fig Target Figure (cleared first).
    @param results Dict {model: SteadyResult}.
    @param problem The Problem.
    @param layer 0-based layer.
    @param axis "x" for a horizontal cut at y = position, "y" for a vertical cut at x = position.
    @param position_mm Cut position in mm (default: the hottest point of the reference model).
    @param picture "off" (no picture), "board" (board with the underlay) or "map" (the same with the temperature map on top). The command line default is "map".
    @param underlay MapView with the copper or image settings of the picture (None: the plain board).
    @param map_alpha Opacity 0 to 1 of the map over an underlay (opaque when nothing is under it).
    @param cmap Colour map name of the map.
    """
    fig.clear()
    b = problem.board
    picture = picture if picture in PICTURES else "map"
    strip = picture != "off" and profile_has_strip(fig)        # Only a narrow figure keeps the strip above the curves
    tx = None
    if strip:
        gs = fig.add_gridspec(2, 1, height_ratios=[1, 3])
        tx, ax = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0])
    else:
        ax = fig.add_subplot(111)
    ref = results.get("fvm") or next(iter(results.values()))
    if position_mm is None and ref.t_max_location is not None:
        position_mm = (ref.t_max_location[2] if axis == "x" else ref.t_max_location[1]) * 1000.0
    position_mm = position_mm if position_mm is not None else (b.height if axis == "x" else b.width) * 500.0
    actual = None                                    # Position of the row or column that the reference model really plots
    curves, ref_curve = [], None
    for name, r in results.items():
        if r.T is None:
            continue
        T = _off_board(r.T[min(layer, r.T.shape[0] - 1)], problem, r.dx, r.dy)
        xs, ys = r.coords()
        if axis == "x":
            i = int(np.argmin(np.abs(ys * 1000.0 - position_mm)))
            xd, yd, pos = xs * 1000, T[i], float(ys[i]) * 1000.0
        else:
            j = int(np.argmin(np.abs(xs * 1000.0 - position_mm)))
            xd, yd, pos = ys * 1000, T[:, j], float(xs[j]) * 1000.0
        ax.plot(xd, yd, label=model_label(name))                # The name of the window, not the key (`fvm`, `lumped`)
        curves.append((xd, yd))
        if r is ref:
            ref_curve = (xd, yd)
        if actual is None or r is ref:
            actual = pos
    if actual is None:
        actual = position_mm
    ax.set_xlabel(("x" if axis == "x" else "y") + " (mm)")
    # The curve is the row or column of cells whose centre is nearest to the cut: say so when it is not where the slider is (the slider read 40.0, the title 39.5).
    # The note is the second line of the title (one line of both was 450 px wide and was cut at both ends in a window of 1000 px or less)
    title_lines = [f"Cut along {axis} at {'y' if axis == 'x' else 'x'} = {actual:.1f} mm"]
    if abs(actual - position_mm) >= 0.05:
        title_lines.append(f"(the cell centre nearest to {position_mm:.1f} mm)")
    ax.set_title(title_lines[0], fontsize=10)
    ax.set_ylabel(f"Layer {layer + 1} temperature, column mean (°C)")
    ax.grid(alpha=0.3)
    src, note = _cut_map_source(results, problem) if picture == "map" else (None, "")
    if picture == "off" or strip:
        ax.legend()
        if strip:
            _draw_cut_picture(tx, problem, layer, axis, actual, picture, underlay, src, cmap, map_alpha, note)
        _finish_profile_texts(fig, ax, title_lines, layer)
        return
    # The inset covers a corner of the plot: the curves are drawn, so the limits (with a little headroom) are known; then the corner is chosen
    lo, hi = ax.get_ylim()
    ax.set_ylim(lo, hi + 0.04 * (hi - lo))
    finite = [(x, y) for x, y in curves if np.isfinite(np.asarray(y, float)).any()]
    peak = None
    if ref_curve is not None and np.isfinite(np.asarray(ref_curve[1], float)).any():
        k = int(np.nanargmax(ref_curve[1]))
        peak = (float(ref_curve[0][k]), float(ref_curve[1][k]))
    corner = choose_inset_corner(ax, finite, peak)
    x0, y0, w, h = _inset_region(corner)
    ins = ax.inset_axes([x0, y0, w, h])
    ins.set_anchor({"ur": "NE", "ul": "NW", "lr": "SE", "ll": "SW"}[corner])    # The board keeps its aspect and hugs the corner
    ins.set_zorder(5)
    _draw_cut_picture(ins, problem, layer, axis, actual, picture, underlay, src, cmap, map_alpha, note)
    ins.patch.set_alpha(1.0)                        # The frame is opaque: the curves never show through
    # The legend to an explicit corner, the emptiest of the other three (never "best", which can land under the picture)
    loc = {"ur": "upper right", "ul": "upper left", "lr": "lower right", "ll": "lower left"}
    others = [c for c in ("ur", "ll", "lr", "ul") if c != corner]
    load = {c: (lambda sh, rg: sh + (10.0 if rg else 0.0))(*_inset_load(ax, finite, peak, c)) for c in others}     # The legend must not hide the peak either
    ax.legend(loc=loc[min(others, key=lambda c: (load[c], others.index(c)))], fontsize=8)
    _finish_profile_texts(fig, ax, title_lines, layer)


def _finish_profile_texts(fig, ax, title_lines, layer):
    """!
    @brief Last step of `draw_profile`: the tick format of the program, then the title and the y label fitted to the figure.
    @details The fit comes last because the legend, the cut picture and the tick labels all move the axes (review: fitted before them, the title of a figure of
             200 x 140 px overhung the right edge by 16 px).
    @param fig Figure.
    @param ax Axes with the curves.
    @param title_lines The lines of the title.
    @param layer 0-based layer (named in the y label).
    """
    engineering_ticks(fig)
    _fit_title_and_ylabel(fig, ax, title_lines, f"Layer {layer + 1} temperature, column mean (°C)")


def _legend_outside(fig, ax, loc="outside right upper", **kw):
    """!
    @brief Put the legend of a bar chart beside the axes, so that it never covers a bar or a value label.
    @param fig Figure of the axes.
    @param ax Axes whose handles are listed.
    @param loc Place of the legend with a constrained layout (default beside the axes at the top; the bar chart with a two-line title uses the lower right, away from the title).
    @param kw Extra keyword arguments of the legend (fontsize).
    """
    handles, labels = ax.get_legend_handles_labels()
    if fig.get_layout_engine() is not None:
        fig.legend(handles, labels, loc=loc, **kw)       # constrained layout leaves room for it
    else:
        ax.legend(handles, labels, loc="upper left", bbox_to_anchor=(1.01, 1.0), borderaxespad=0.0, **kw)


@_with_engineering_ticks
def draw_comparison(fig, results, reference=None):
    """!
    @brief Bar chart of the whole board in every model: two groups (Tmax of the column, Tmean of all layers) with one bar per model.
    @details The bars follow the order of the parts table (the reference first, then the program order) and keep the colour of their model whatever other models ran.
             The reference is hatched and outlined and named in the legend and in the two-line title; the values are written upright on the bars (they fit a narrow bar and
             never meet the next one); the axis starts at zero (no cut axis). The hatch colour is set explicitly so that the chart reads on the light and the dark theme.
    @param fig Target Figure (cleared first).
    @param results Dict {model: SteadyResult}.
    @param reference Key of the reference model (None: the FVM when it ran, else the first model).
    """
    fig.clear()
    ax = fig.add_subplot(111)
    names = model_order(list(results), reference if reference in results else ("fvm" if "fvm" in results else next(iter(results), None)))
    ref = names[0] if names else None
    n = max(len(names), 1)
    width = 0.8 / n
    text = matplotlib.rcParams["text.color"]
    top = max([float(results[m].t_max) for m in names] + [1.0])
    for k, m in enumerate(names):
        vals = [float(results[m].t_max), float(results[m].t_mean)]
        label = f"{model_label(m)} (reference)" if m == ref else model_label(m)
        bars = ax.bar(np.arange(2) + (k - (n - 1) / 2) * width, vals, width, color=model_color(m), label=label)
        for b, v in zip(bars, vals):
            if m == ref:
                b.set_hatch("///")
                b.set_edgecolor(text)
                b.set_linewidth(1.0)
                b.set_hatchcolor("white")                  # Explicit: the hatch would otherwise take the theme's text colour and vanish against the outline
            tall = v > 0.12 * top                          # A short bar cannot hold the upright number: it goes above it
            ax.text(b.get_x() + b.get_width() / 2, v - 0.015 * top if tall else v + 0.01 * top, f"{v:.1f}", rotation=90, ha="center", va="top" if tall else "bottom",
                    fontsize=7, color="white" if tall else text, fontweight="bold" if m == ref else "normal",
                    bbox=dict(boxstyle="square,pad=0.1", fc=model_color(m), ec="none") if (m == ref and tall) else None)   # A plain patch under the number of the hatched bar
    ax.set_xticks(np.arange(2))
    ax.set_xticklabels(["Tmax (column)", "Tmean (all layers)"], fontsize=9)
    ax.set_ylabel("Temperature (°C)")                  # Both groups: the column maximum and the all-layer mean are named by the group labels
    ax.set_ylim(0, top * 1.08)
    ax.set_title(f"All models - the whole board\nreference {model_label(ref)} (hatched), column", fontsize=10)
    ax.grid(axis="y", alpha=0.3)
    # Lower right, like the heater bars: the title has two lines and the upper right would sit on top of it
    _legend_outside(fig, ax, loc="outside right lower", fontsize=8)


@_with_engineering_ticks
def draw_bars(fig, labels, series, ylabel="Temperature (°C)", title=""):
    """!
    @brief Grouped bar chart, for example heater or zone temperatures.
    @param fig Target Figure (cleared first).
    @param labels Category names.
    @param series Dict {series name: list of values (nan allowed)}.
    @param ylabel Y axis label.
    @param title Chart title.
    """
    fig.clear()
    ax = fig.add_subplot(111)
    n = max(len(series), 1)
    x = np.arange(len(labels))
    width = 0.8 / n
    for k, (name, vals) in enumerate(series.items()):
        vals = [np.nan if v is None else v for v in vals]
        ax.bar(x + (k - (n - 1) / 2) * width, vals, width, label=name)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=20, ha="right", fontsize=8)
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=10)
    ax.grid(axis="y", alpha=0.3)
    # Lower right: the title may have two lines (it names the model) and the upper right would sit on top of it
    _legend_outside(fig, ax, loc="outside right lower", fontsize=8)


@_with_engineering_ticks
def draw_convergence(fig, rows):
    """!
    @brief Maximum temperature versus FVM cell size.
    @param fig Target Figure (cleared first).
    @param rows List of (cell_mm, t_max, seconds).
    """
    fig.clear()
    ax = fig.add_subplot(111)
    rows = sorted(rows)
    ax.plot([r[0] for r in rows], [r[1] for r in rows], "o-")
    ax.invert_xaxis()
    ax.set_xlabel("Cell size (mm)")
    ax.set_ylabel("Tmax (°C)")
    ax.set_title("FVM grid convergence")
    ax.grid(alpha=0.3)


@_with_engineering_ticks
def draw_transient(fig, tr):
    """!
    @brief Maximum and mean temperature versus time with the steady-state level.
    @param fig Target Figure (cleared first).
    @param tr A TransientResult.
    """
    fig.clear()
    ax = fig.add_subplot(111)
    t = tr.times[1:]
    ax.semilogx(t, tr.t_max[1:], label="Tmax")
    ax.semilogx(t, tr.t_mean[1:], label="Tmean")
    ax.axhline(tr.steady_t_max, color="gray", ls="--", label="steady Tmax")
    tau = tr.time_constant()
    if np.isfinite(tau):
        ax.axvline(tau, color="C3", ls=":", label=f"63 % at {tau:.1f} s")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel(COLUMN_LABEL)
    ax.grid(alpha=0.3, which="both")
    ax.legend()


@_with_engineering_ticks
def draw_profile_series(fig, result, problem, limit_c=None):
    """!
    @brief Temperature of the last window versus time: the hottest point of the board and under every heater, a part at its face (the node plus the drop over the laminate where its copper is absent).
    @details A heater in the regime "average + ripple" (docs/theory.md 10.5) also gets a shaded band from the bottom to the top of its closed-form wave about its mean
             (ProfileResult.t_heaters_mean plus minus_c and plus_c, degC): its curve is the wave averaged over each step and cannot show a wave faster than the steps, the band can.
    @param fig Target Figure (cleared first).
    @param result A ProfileResult with a time simulation.
    @param problem The Problem (heater names).
    @param limit_c Optional temperature limit drawn as a line.
    """
    fig.clear()
    ax = fig.add_subplot(111)
    t = result.times - result.times[0]
    ax.plot(t, result.t_max, color="#888888", lw=4.0, alpha=0.5, zorder=1, label="hottest of the board (nodes and part faces)")
    for j, h in enumerate(problem.heaters):
        if h.profile is not None or len(problem.heaters) > 1:
            line, = ax.plot(t, result.t_heaters[j], lw=1.0, label=h.name or f"Heater {j + 1}")
            # A heater with a closed-form ripple: the band between the bottom and the top of its wave about its mean (the curve is sampled at the steps of the run and a fast wave
            # would alias, the band does not)
            for r in getattr(result, "ripple", []):
                if r["index"] == j and result.t_heaters_mean is not None:
                    ax.fill_between(t, result.t_heaters_mean[j] + r["minus_c"], result.t_heaters_mean[j] + r["plus_c"], color=line.get_color(), alpha=0.18, lw=0,
                                    label=f"{h.name or f'Heater {j + 1}'}: ripple band ({num(r['swing_c'], 3)} K)")
    ax.axhline(result.steady_average_max, color="#2a9d8f", ls="--", lw=1.0, label="steady, average power")
    ax.axhline(result.steady_peak_max, color="#e63946", ls=":", lw=1.0, label="steady, peak power (bound)")
    if limit_c is not None:
        ax.axhline(limit_c, color="#ff00cc", lw=1.2, label=f"limit {num(limit_c)} °C")
    ax.set_xlabel("Time in the last window (s)")
    ax.set_ylabel(COLUMN_LABEL)
    ax.set_title(f"{model_label(result.model)}: peak {result.peak:.1f} °C, minimum {result.minimum:.1f} °C, "
                 f"oscillation {result.oscillation:.1f} K", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)


@_with_engineering_ticks
def draw_peak_map(fig, result, problem, layer=0, cmap="inferno"):
    """!
    @brief Highest temperature reached at every point during the last window.
    @param fig Target Figure (cleared first).
    @param result A ProfileResult with a time simulation.
    @param problem The Problem.
    @param layer 0-based layer.
    @param cmap Colormap name.
    """
    draw_field(fig, result.peak_map[layer], problem, result.dx, result.dy, cmap=cmap, layer=layer,
               title=f"{model_label(result.model)} - layer {layer + 1}: peak temperature during the cycle "
                     f"(max {float(result.peak_map[layer].max()):.1f} °C)", label="Peak temperature (°C)")


@_with_engineering_ticks
def draw_waveforms(fig, problem, cycles=2.0):
    """!
    @brief Power of every heater with a profile over a few periods of the slowest one.
    @param fig Target Figure (cleared first).
    @param problem The Problem.
    @param cycles Number of periods of the longest wave shown.
    """
    fig.clear()
    ax = fig.add_subplot(111)
    waves = [(i, h) for i, h in enumerate(problem.heaters) if h.profile is not None]
    if not waves:
        ax.text(0.5, 0.5, "No heater has a power profile", ha="center", va="center", transform=ax.transAxes)
        return
    # Show a few periods of the slowest repeating profile, or the whole length of a one-shot profile
    longest = max(h.profile.period for _, h in waves)
    span = (cycles if any(h.profile.repeat for _, h in waves) else 1.05) * longest
    t = np.linspace(0.0, span, 4000, endpoint=False)
    for i, h in waves:
        w = h.profile
        label = f"{h.name or f'Heater {i + 1}'}: average {w.average():.2f} W"
        iv = w.intervals()
        lo, hi = min(p for _, _, p in iv), max(p for _, _, p in iv)
        if w.repeat and span / w.period > 40:
            # Too many cycles to draw: show the swing as a band and the average as a line
            line, = ax.plot(t, np.full_like(t, w.average()), lw=1.4, label=label + f" (repeats at {num(1.0 / w.period)} Hz)")
            ax.fill_between(t, lo, hi, color=line.get_color(), alpha=0.18)
            continue
        edges = np.array([a for a, _, _ in iv])
        values = np.array([p for _, _, p in iv])
        phase = t % w.period if w.repeat else np.minimum(t, w.period - 1e-12)
        p = values[np.clip(np.searchsorted(edges, phase, side="right") - 1, 0, len(values) - 1)]
        if not w.repeat:
            p = np.where(t > w.period, values[-1], p)                       # The last power is held after the end
        ax.step(t, p, where="post", lw=1.4, label=label + ("" if w.repeat else " (one-shot)"))
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Power (W)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)


# ------------------------------------------------------------------ file wrappers

def plot_profile_series(result, problem, path):
    """!
    @brief Save the temperature-versus-time plot of a time simulation.
    @param result A ProfileResult.
    @param problem The Problem.
    @param path Output PNG path.
    """
    fig = new_figure(7.5, 4.5)
    draw_profile_series(fig, result, problem)
    _save(fig, path)


def plot_peak_map(result, problem, path):
    """!
    @brief Save the peak-temperature map of the top layer.
    @param result A ProfileResult.
    @param problem The Problem.
    @param path Output PNG path.
    """
    fig = new_figure(6.5, 5.0)
    draw_peak_map(fig, result, problem)
    _save(fig, path)


def _save(fig, path, dpi=150):
    """!
    @brief Save a figure as PNG.
    @param fig Figure with an Agg canvas.
    @param path Output path.
    @param dpi Resolution.
    """
    fig.savefig(path, dpi=dpi)


def plot_fields(result, problem, path, view=None, cmap="inferno"):
    """!
    @brief Save the all-layers temperature map.
    @param result A SteadyResult with a field.
    @param problem The Problem.
    @param path Output PNG path.
    @param view Optional MapView (Smooth, Terrain, the copper or the image under the map); None draws the cells as solved.
    @param cmap Colormap name.
    """
    fig = new_figure(4.6 * result.T.shape[0] + 1.2, 4.6)
    draw_fields(fig, result, problem, cmap=cmap, view=view)
    _save(fig, path)


def plot_surface(result, problem, path, face, cmap="inferno"):
    """!
    @brief Save the surface-temperature map of one outer face (only on request: Simulation.save(surface_files=True), CLI `--surface-files`).
    @param result A SteadyResult with arrays["T_surface"] (FVM or FDM).
    @param problem The Problem.
    @param path Output PNG path.
    @param face 0 for the top face of layer 1, 1 for the bottom face of the last layer.
    @param cmap Colormap name.
    """
    fig = new_figure(6.4, 4.8)
    draw_surface(fig, result, problem, face, cmap=cmap)
    _save(fig, path)


def plot_profiles(results, problem, path, picture="map", underlay=None, map_alpha=0.7, cmap=CMAPS[0]):
    """!
    @brief Save the temperature profile through the hottest row of the top layer, with the cut picture over the curves.
    @details The default `picture` "map" (the board with the temperature map) is the command line's choice; "board" and "off" are the alternatives.
    @param results Dict {model: SteadyResult}.
    @param problem The Problem.
    @param path Output PNG path.
    @param picture "off", "board" or "map".
    @param underlay MapView with a copper or image underlay for the picture, or None for the plain board.
    @param map_alpha Opacity 0 to 1 of the map over an underlay.
    @param cmap Colour map name of the map.
    """
    fig = new_figure(7, 4)
    draw_profile(fig, results, problem, picture=picture, underlay=underlay, map_alpha=map_alpha, cmap=cmap)
    _save(fig, path)


def plot_comparison(results, path, reference=None):
    """!
    @brief Save the model comparison bars.
    @param results Dict {model: SteadyResult}.
    @param path Output PNG path.
    @param reference Key of the reference model (None: the FVM when it ran, else the first model).
    """
    fig = new_figure(7, 4)
    draw_comparison(fig, results, reference)
    _save(fig, path)


def plot_convergence(rows, path):
    """!
    @brief Save the grid convergence plot.
    @param rows List of (cell_mm, t_max, seconds).
    @param path Output PNG path.
    """
    fig = new_figure(6, 4)
    draw_convergence(fig, rows)
    _save(fig, path)


def plot_transient(tr, path):
    """!
    @brief Save the transient curves.
    @param tr A TransientResult.
    @param path Output PNG path.
    """
    fig = new_figure(7, 4)
    draw_transient(fig, tr)
    _save(fig, path)


def frame_spacing(tr, problem):
    """!
    @brief Sample spacing of the frames of a transient: cells for the FVM and Analytic, grid points for the FDM.
    @param tr A TransientResult.
    @param problem The Problem (board size).
    @return Tuple (dx, dy) in metres.
    """
    ny, nx = tr.frames.shape[2], tr.frames.shape[3]
    if tr.grid == "nodes":
        return problem.board.width / (nx - 1), problem.board.height / (ny - 1)
    return problem.board.width / nx, problem.board.height / ny


def save_transient_gif(tr, problem, path, layer=0, fps=8, cmap="inferno", view=None):
    """!
    @brief Animated GIF of the temperature evolution of one layer in physical time.
    @details Frames come from the transient FVM solution (implicit time stepping of the same
             matrices as the steady solution), so the time shown is real time, not solver iterations.
    @param tr A TransientResult.
    @param problem The Problem.
    @param path Output GIF path.
    @param layer 0-based layer shown.
    @param fps Frames per second.
    @param cmap Colormap name.
    @param view Optional MapView (Smooth, an underlay: copper or image, under every frame); None draws the frames as before.
    """
    from matplotlib.animation import PillowWriter

    vmin, vmax = tr.ambient, float(tr.frames[:, layer].max())
    fig = new_figure(6.2, 5.0)
    dx, dy = frame_spacing(tr, problem)
    writer = PillowWriter(fps=fps)
    with writer.saving(fig, path, dpi=90):
        for k in range(len(tr.times)):
            draw_field(fig, tr.frames[k, layer], problem, dx, dy, cmap=cmap, vmin=vmin, vmax=vmax, label=COLUMN_LABEL,
                       layer=layer, title=f"Layer {layer + 1}  t = {tr.times[k]:.2f} s  "
                                          f"Tmax = {tr.t_max[k]:.1f} °C", view=view)
            writer.grab_frame()
