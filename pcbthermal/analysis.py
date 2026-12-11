#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file analysis.py
@brief Post-processing of steady results: hotspots, gradients, zone and heater statistics.

All functions take a SteadyResult that carries a temperature field (T is not None) and,
where needed, the Problem that produced it.
"""

import numpy as np
from scipy import ndimage

from . import thickness
from .geometry import BOARD_SAMPLES, exact_coverage, part_weights, points_in_polygon, polygon_area, polygon_centroid


def _require_field(result):
    """!
    @brief Make sure a result carries a temperature field.
    @param result A SteadyResult.
    @throws ValueError If the model does not resolve a field.
    """
    if result.T is None:
        raise ValueError(f"the '{result.model}' result has no temperature field")


def hotspots(result, threshold):
    """!
    @brief Connected regions hotter than a threshold, per layer.
    @details `t_max` is the column read-out (the layer mean through the copper) at the hot-spot point, the cell (node) of the region where that value peaks; x_mm and y_mm are
             that point. The other read-outs of the SAME region are beside it, never instead of it, each the maximum over the region on the outer face of the copper (a hotspot on
             the first or the last layer only): `t_surface` (the hottest surface value of the region, for a result that holds arrays["T_surface"]; None otherwise), its
             `surface_kind` ("estimate", "computed", "resolved") and `t_point` (the hottest mesh node of the region, the point read-out of the FEM; None otherwise). A maximum, as
             the zone and part tables give, so that the row never shows a surface or a node below the hottest one of the hotspot (review: the first version read the cell of the
             column maximum only). Which points are found, and every `t_max`, are the same as without these keys.
    @param result A SteadyResult with a field.
    @param threshold Temperature limit in degC.
    @return List of dicts sorted by temperature: layer (1-based), t_max (degC, column), x_mm, y_mm, area_mm2, cells, readout ("column"), t_surface (degC or None),
            surface_kind (str or None), t_point (degC or None).
    """
    _require_field(result)
    out = []
    cell_area = result.dx * result.dy
    xs, ys = result.coords()
    n_layers = result.T.shape[0]
    arr = result.arrays
    for l in range(n_layers):
        mask = result.T[l] > threshold
        labels, n = ndimage.label(mask)
        # The outer faces only have a surface (a part on an inner layer has none: its temperature is continuous across the interface)
        face = (0 if l == 0 else 1) if l in (0, n_layers - 1) else None
        for k in range(1, n + 1):
            region = labels == k
            vals = np.where(region, result.T[l], -np.inf)
            i, j = np.unravel_index(int(np.argmax(vals)), vals.shape)
            row = {"layer": l + 1, "t_max": float(vals[i, j]),
                   "x_mm": xs[j] * 1000.0, "y_mm": ys[i] * 1000.0,
                   "area_mm2": float(region.sum() * cell_area * 1e6), "cells": int(region.sum()),
                   "readout": "column", "t_surface": None, "surface_kind": None, "t_point": None}
            # The surface and the node values are the maxima over the region (the finite ones: a cell with no surface, such as the Analytic over absent copper, is skipped)
            for key, name in (("T_surface", "t_surface"), ("T_point", "t_point")):
                if face is not None and key in arr:
                    vals_k = np.asarray(arr[key][face])[region]
                    vals_k = vals_k[np.isfinite(vals_k)]
                    if vals_k.size:
                        row[name] = float(vals_k.max())
            if row["t_surface"] is not None:
                row["surface_kind"] = thickness.surface_kind(result, face)
            out.append(row)
    return sorted(out, key=lambda r: -r["t_max"])


def gradient_magnitude(result):
    """!
    @brief Magnitude of the in-plane temperature gradient of every layer.
    @details A LPTN or Analytic result of a board with an outline is the field of the rectangle of the same area stretched by 1/s onto
             the box (`SteadyResult.equivalent_scale`); its gradient is taken on the spacing that was solved (dx s, dy s), since the stretched
             spacing would make it s times too small.
    @param result A SteadyResult with a field.
    @return Array (layers, ny, nx) in K/mm.
    """
    _require_field(result)
    s = result.equivalent_scale or 1.0
    g = np.empty_like(result.T)
    for l in range(result.T.shape[0]):
        gy, gx = np.gradient(result.T[l], result.dy * s * 1000.0, result.dx * s * 1000.0)
        g[l] = np.hypot(gx, gy)
    return g


def _board_mask(result, outline):
    """!
    @brief Which samples of a result field lie on the board (cells or nodes the models take as on the board).
    @details Off the board the FVM, FDM and 3D solid pin the field to the ambient (and the LPTN and Analytic fields, stretched back from
             the rectangle of the same area, hold values that belong to no board), so a statistic over a polygon that crosses the outline
             must leave those samples out. The test is the one of the models: exact board cover of at least 0.01 on the cells
             (FVM, 3D solid) and the same cover averaged on the nodes (FDM).
    @param result A SteadyResult with a field.
    @param outline Board outline vertices (n, 2) in metres, or None for a rectangular board.
    @return Boolean array (ny, nx) of the field, or None for a rectangular board (every sample is on it).
    """
    if outline is None:
        return None
    ny, nx = result.T.shape[1:]
    if result.grid == "nodes":
        # The node control volume shares the four cells around the node (as fdm._node_average does)
        c = exact_coverage(outline, nx - 1, ny - 1, result.dx, result.dy)
        acc = np.zeros((ny, nx))
        cnt = np.zeros((ny, nx))
        for di in (0, 1):
            for dj in (0, 1):
                acc[di:di + ny - 1, dj:dj + nx - 1] += c
                cnt[di:di + ny - 1, dj:dj + nx - 1] += 1.0
        return acc / cnt >= 0.01
    return exact_coverage(outline, nx, ny, result.dx, result.dy) >= 0.01


def _footprint_stats(result, polygon, layer, outline=None, face=False):
    """!
    @brief Coverage-weighted mean and maximum temperature under a polygon on one layer, over the part of it that is on the board.
    @details With an outline, a cell is weighted by the share of it that is both in the polygon and on the board (the cells off the board
             hold the ambient and would pull the mean and the minimum down); without one the weight is the coverage of the polygon.
             With `face` the temperature read is the one at the face of the part: where the copper under a part is absent the FVM and FDM add the drop of the half layer of
             laminate between their node and the face (laminate.face_terms, stored in the result), to the maximum in full and to the mean by the bare share of each cell.
    @param result A SteadyResult with a field.
    @param polygon Vertices (n, 2) in metres.
    @param layer 0-based layer.
    @param outline Board outline vertices (n, 2) in metres, or None for a rectangular board.
    @param face True to add the face terms of the result (the part's own temperature); False for a zone or a ring, which have no heat source.
    @return Tuple (mean, max, min); a polygon that covers no sample reads the cell (node) of its centroid; (nan, nan, nan) if that is off the board.
    """
    ny, nx = result.T.shape[1:]
    on_board = _board_mask(result, outline)
    if result.grid == "nodes":
        # A node field has no cells: use the nodes inside the polygon (with the left and bottom edge in)
        xs, ys = result.coords()
        X, Y = np.meshgrid(xs, ys)
        cov = points_in_polygon(X.ravel(), Y.ravel(), polygon).reshape(X.shape).astype(float)
    else:
        # Share of every cell in the polygon and on the board (the plain coverage without an outline)
        # Exact with an outline, or the models' lattice in their sampled fallback (a polygon that crosses itself); the plain 4 x 4 coverage of a rectangular board is kept
        cov = part_weights(polygon, outline, nx, ny, result.dx, result.dy, samples=BOARD_SAMPLES if outline is not None else 4)
    if on_board is not None:
        cov = cov * on_board
    if cov.sum() <= 0:
        # A part smaller than a cell can fall between the 4 x 4 samples of every cell it touches (zero cover), or between the nodes of a node field: read
        # the cell of its centroid (the node nearest to it), where the FVM and the 3D solid (the FDM) put the power of such a part, when it is on the board,
        # instead of a NaN statistic
        c = polygon_centroid(polygon)
        if result.grid == "nodes":
            ci, cj = int(round(c[1] / result.dy)), int(round(c[0] / result.dx))
        else:
            ci, cj = int(c[1] // result.dy), int(c[0] // result.dx)
        if 0 <= ci < ny and 0 <= cj < nx and (on_board is None or on_board[ci, cj] > 0):
            cov = np.zeros((ny, nx))
            cov[ci, cj] = 1.0
    if cov.sum() <= 0:
        return float("nan"), float("nan"), float("nan")
    li = min(layer, result.T.shape[0] - 1)
    T = result.T[li]
    inside = cov > 0
    T_peak, T_mean = T, T
    if face and "face_peak" in result.arrays:
        T_peak, T_mean = T + result.arrays["face_peak"][li], T + result.arrays["face_mean"][li]
    return float((T_mean * cov).sum() / cov.sum()), float(T_peak[inside].max()), float(T[inside].min())


def surface_stats(result, polygon, layer, outline=None):
    """!
    @brief Surface read-out under a part: the hottest and the mean temperature of the outer face of its layer, and whether the estimate is an upper one.
    @details Beside the column read-out of _footprint_stats, never instead of it: nothing that decides a number (Tj, margin, power limit, top path, power coefficient, Power
             Calculator, calibration) reads these. Only a part on the first layer (top face) or the last (bottom face) has one, and only when the result holds arrays["T_surface"]
             (thickness.attach, attach_field, attach_solid: every steady FVM, FDM, Analytic and 3D solid result, no threshold; the FEM fills it itself).
    @param result A SteadyResult with a field.
    @param polygon Footprint vertices (n, 2) in metres.
    @param layer 0-based layer of the part.
    @param outline Board outline vertices in metres or None.
    @return Tuple (t_max_surface, t_mean_surface, estimate_is_upper) or None when the result has no surface for that part.
    """
    arr = result.arrays
    n = result.T.shape[0]
    if "T_surface" not in arr or result.T is None or layer not in (0, n - 1):
        return None
    face = 0 if layer == 0 else 1
    surf, mean = arr["T_surface"][face], arr["T_surface_mean"][face]
    if not np.isfinite(surf).any():
        return None
    ny, nx = result.T.shape[1:]
    on_board = _board_mask(result, outline)
    if result.grid == "nodes":
        xs, ys = result.coords()
        X, Y = np.meshgrid(xs, ys)
        cov = points_in_polygon(X.ravel(), Y.ravel(), polygon).reshape(X.shape).astype(float)
    else:
        cov = part_weights(polygon, outline, nx, ny, result.dx, result.dy, samples=BOARD_SAMPLES if outline is not None else 4)
    if on_board is not None:
        cov = cov * on_board
    cov = cov * np.isfinite(surf)
    if cov.sum() <= 0:
        return None
    inside = cov > 0
    flag = bool(arr["T_surface_flag"][face][inside].any()) if "T_surface_flag" in arr else False
    return float(surf[inside].max()), float((np.nan_to_num(mean) * cov).sum() / cov.sum()), flag


def point_max(result, polygon, layer, outline=None):
    """!
    @brief The hottest mesh node of the finite-element model under a part, on the outer face of its layer.
    @details A read-out of its own beside the column and the surface (the FEM only: arrays["T_point"], the hottest node of each face in each cell). It is a node value, not a cell
             mean, so it is never compared with the cell values of the other models; the window shows it in a tooltip and the report in a line.
    @param result A SteadyResult with a field.
    @param polygon Footprint vertices (n, 2) in metres.
    @param layer 0-based layer of the part.
    @param outline Board outline vertices in metres or None.
    @return Hottest node temperature in degrees Celsius, or None when the result has no point read-out for that part (not the FEM, or a part on an inner layer).
    """
    arr = result.arrays
    n = result.T.shape[0]
    if "T_point" not in arr or layer not in (0, n - 1):
        return None
    pts = arr["T_point"][0 if layer == 0 else 1]
    ny, nx = result.T.shape[1:]
    cov = part_weights(polygon, outline, nx, ny, result.dx, result.dy, samples=BOARD_SAMPLES if outline is not None else 4)
    inside = (cov > 0) & np.isfinite(pts)
    return float(pts[inside].max()) if inside.any() else None


def zone_stats(result, problem):
    """!
    @brief Mean, maximum and minimum temperature of every copper zone (column read-out), with the surface beside it for a zone on an outer layer.
    @details The column values are `_footprint_stats` as always. A zone on the first or the last layer of a result that holds the surface read-out also gets `t_mean_surface` and
             `t_max_surface` (the outer face of the copper under the zone, `surface_stats`) and its `surface_kind`; they are None where there is none (inner layer, the LPTN, a
             face that the model does not read out).
    @param result A SteadyResult with a field.
    @param problem The Problem that owns the zones.
    @return List of dicts: name, layer (1-based), t_mean, t_max, t_min (degC, column), t_mean_surface, t_max_surface (degC or None), surface_kind (str or None).
    """
    _require_field(result)
    rows = []
    for k, z in enumerate(problem.zones):
        mean, mx, mn = _footprint_stats(result, z.polygon, z.layer, problem.board.outline)
        row = {"name": z.name or f"Zone {k + 1}", "layer": z.layer + 1,
               "t_mean": mean, "t_max": mx, "t_min": mn, "t_mean_surface": None, "t_max_surface": None, "surface_kind": None}
        surf = surface_stats(result, z.polygon, z.layer, problem.board.outline)
        if surf is not None:
            row["t_max_surface"], row["t_mean_surface"] = surf[0], surf[1]
            row["surface_kind"] = thickness.surface_kind(result, 0 if z.layer == 0 else 1)
        rows.append(row)
    return rows


RING_INNER = 0.5e-3           # The reference ring of the junction-to-board parameter starts 0.5 mm outside the package outline (m)
RING_OUTER = 1.5e-3           # and ends 1.5 mm outside it, around the 1 mm of the JEDEC definition (m)


def _ring_mean(result, polygon, layer, outline=None):
    """!
    @brief Mean board temperature in a ring around a footprint (the reference of the junction-to-board characterisation parameter).
    @param result A SteadyResult with a field.
    @param polygon Footprint vertices (n, 2) in metres; its bounding box is the package outline.
    @param layer 0-based layer of the part.
    @param outline Board outline vertices (n, 2) in metres, or None for a rectangular board; the samples of the ring off the board are left out.
    @return Mean temperature in degC, or None when the grid has no cell centre of the board in the ring (a coarse grid).
    """
    xs, ys = result.coords()
    x0, y0 = polygon.min(axis=0)
    x1, y1 = polygon.max(axis=0)
    X, Y = np.meshgrid(xs, ys)
    outer = (X >= x0 - RING_OUTER) & (X <= x1 + RING_OUTER) & (Y >= y0 - RING_OUTER) & (Y <= y1 + RING_OUTER)
    inner = (X >= x0 - RING_INNER) & (X <= x1 + RING_INNER) & (Y >= y0 - RING_INNER) & (Y <= y1 + RING_INNER)
    ring = outer & ~inner
    on_board = _board_mask(result, outline)
    if on_board is not None:
        ring &= on_board                         # Off the board the field is the ambient: not a board temperature
    if not ring.any():
        return None
    return float(result.T[min(layer, result.T.shape[0] - 1)][ring].mean())


def part_split(heater, t_max, power, ambient):
    """!
    @brief Junction temperature and the heat taken by the top path of one part, for the hottest board point under it.
    @details Junction node joined to the board by theta and to the ambient by the top resistance R: with P_b the heat into the board,
             Tj - Ta = (T_max - Ta) + P_b theta and P_b = P - (Tj - Ta)/R, hence Tj - Ta = (T_max - Ta + P theta)/(1 + theta/R).
             The top heat is limited to [0, P] (the board does not feed the part). Without a top path all the power enters the board.
    @param heater A Heater.
    @param t_max Hottest board temperature under the footprint in degC.
    @param power Total power dissipated by the part in W.
    @param ambient Ambient temperature in degC.
    @return Tuple (t_junction or None without theta in degC, power_top in W).
    """
    theta = heater.junction_theta()                      # A component: its junction-to-pad theta; a pure source: the interface under it (0 = direct contact)
    if theta <= 0:
        return None, 0.0
    r_top = heater.top_resistance()
    if r_top <= 0:
        return t_max + power * theta, 0.0
    rise = (t_max - ambient + power * theta) / (1.0 + theta / r_top)
    p_top = min(max(rise / r_top, 0.0), power)
    return t_max + (power - p_top) * theta, p_top


def heater_stats(result, problem, powers=None):
    """!
    @brief Temperatures under every heater and, for a part, the junction temperature, its margin and the power limit.
    @details With the junction-to-pad resistance theta Tj = hottest board point under the footprint + P_board theta (worst case: P_board = P, all the power enters the board;
             with a top path P_board = P minus the heat of the top path, see part_split);
             with psi_jb the second estimate is Tj = mean board temperature in the 0.5 to 1.5 mm ring around the outline + psi_jb P. The device temperature
             used for the limit is Tj (or the hottest point under a part without theta). The power limit is the dissipation that brings the device to tj_max
             with the board's response of this run (linear in the power for constant coefficients).
    @param result A SteadyResult with a field (a LPTN result also carries arrays["heater_peak"], the own peak of each powered part, which t_max then reads).
    @param problem The Problem that owns the heaters.
    @param powers Powers actually dissipated in W, one per heater (default: the powers of the problem; they differ when a power temperature coefficient is set).
    @return List of dicts: name, layer (1-based), power_w, power_nominal_w (the power typed), t_mean, t_max, t_junction (None without theta), t_ring (None on a coarse grid),
            t_junction_psi (None without psi_jb), power_top_w and power_board_w (split of the power between the top path and the board), surface_bound_k (Lumped only: the through-thickness term q t / 2k of a part on an outer layer in K, a measured upper value for surface minus column; the Lumped has no surface), r_top (K/W, 0 without a top path), tj_max (0 = none), margin_k (None without tj_max), p_limit_w (None without tj_max), theta, psi_jb, power_tc.
    """
    _require_field(result)
    rows = []
    amb = result.ambient
    for k, h in enumerate(problem.heaters):
        power = h.power if powers is None else float(powers[k])
        mean, mx, _ = _footprint_stats(result, h.polygon, h.layer, problem.board.outline, face=True)
        peak = result.arrays.get("heater_peak")
        if peak is not None and k < len(peak) and np.isfinite(peak[k]):
            # The LPTN paints the footprint with its node; the part's own peak (node + peak term + the other parts at its centre) is what its board maximum uses,
            # so the part rows read it too (never below the drawn field)
            mx = max(mx, float(peak[k]))
        tj, p_top = part_split(h, mx, power, amb)
        device = tj if tj is not None else mx
        ring = _ring_mean(result, h.polygon, h.layer, problem.board.outline)
        row = {"name": h.name or f"Heater {k + 1}", "layer": h.layer + 1, "power_w": power, "t_mean": mean, "t_max": mx,
               "power_nominal_w": h.power, "t_junction": tj, "t_ring": ring,
               "t_junction_psi": ring + (power - p_top) * h.psi_jb if (h.psi_jb > 0 and ring is not None) else None,
               "tj_max": h.tj_max, "margin_k": h.tj_max - device if h.tj_max > 0 else None, "p_limit_w": None,
               "theta": h.junction_theta(), "psi_jb": h.psi_jb, "power_tc": h.power_tc,
               "power_top_w": p_top, "power_board_w": power - p_top, "r_top": h.top_resistance()}
        if h.tj_max > 0 and power > 0 and device > amb:
            row["p_limit_w"] = power * (h.tj_max - amb) / (device - amb)
        # The surface read-out BESIDE the column one, only when the result has it (thick outer copper, FVM and FDM); no other key of the row reads it
        surf = surface_stats(result, h.polygon, h.layer, problem.board.outline)
        if surf is not None:
            row["t_max_surface"], row["t_mean_surface"], row["surface_upper"] = surf
        elif result.model == "lumped" and power > 0 and h.layer in (0, problem.board.layers - 1) and polygon_area(h.polygon) > 0:
            # The Lumped has no face flux and gives no surface; the through-thickness term q t / 2k of the footprint flux is the only thing it can say (thickness.lumped_surface_note)
            row["surface_bound_k"] = float(thickness.column_bound(problem.board.copper_thickness[h.layer], problem.board.materials.k_copper, (power - p_top) / polygon_area(h.polygon)))
        rows.append(row)
    return rows


def block_stats(result, problem):
    """!
    @brief Temperature of the metal blocks and the heat they take, one row per face that carries blocks.
    @param result A SteadyResult from the FVM, the FDM or the FEM (the block mean through its thickness; other models have no blocks).
    @param problem The Problem that owns the heatsinks.
    @return List of dicts: name, face ("top" or "bottom"), t_mean, t_max, w_to_block (heat entering the block through the interface,
            W) and w_to_air (heat leaving through its exposed surface, W); empty without blocks.
    """
    rows = []
    n = problem.board.layers
    for face, tag in ((0, "top"), (1, "bottom")):
        if f"block_{tag}_max" not in result.extras:
            continue
        names = [s.name or f"Heatsink {k + 1}" for k, s in enumerate(problem.heatsinks)
                 if s.is_block() and (0 if (s.layer == 0 or n == 1) else 1) == face]
        rows.append({"name": ", ".join(names), "face": tag, "t_mean": result.extras[f"block_{tag}_mean"],
                     "t_max": result.extras[f"block_{tag}_max"], "w_to_block": result.extras[f"block_{tag}_w_to_block"],
                     "w_to_air": result.extras[f"block_{tag}_w_to_air"]})
    return rows


def extreme_points(field, mask, dx, dy, nodes=False, hot=None):
    """!
    @brief The hottest and the coolest sample of a field on the board, with their positions (shared by the Results maps and the map on the board).
    @details The extremes are taken over the samples that the map draws (`mask`, the cells on the board; NaN ignored), so they are the two ends of the colour bar under Auto
             range. A cell is at its centre, a grid point (`nodes`) at its own position.
    @param field Array (ny, nx) of temperatures in degC.
    @param mask Boolean array (ny, nx), True for the samples on the board, or None for all.
    @param dx Spacing along x in metres.
    @param dy Spacing along y in metres.
    @param nodes True when the field holds values at grid points (the first sample sits at 0), False for cell values (the first centre sits at half a cell).
    @param hot Optional (tmax_degC, (x_mm, y_mm)): the hottest point as the MODEL reports it (`SteadyResult.t_max` and `t_max_location`, for the LPTN the peak of
           a part); it replaces the computed hottest sample, so only the coolest point is taken from the drawn field. None computes both ends.
    @return dict with `tmax`, `tmin` (degC) and `pmax`, `pmin` ((x, y) in millimetres), or None when no sample is finite.
    """
    f = np.asarray(field, float)
    ok = np.isfinite(f) if mask is None else (np.isfinite(f) & np.asarray(mask, bool))
    if not ok.any():
        return None
    warm = np.where(ok, f, -np.inf)
    cold = np.where(ok, f, np.inf)
    jmax, imax = np.unravel_index(int(np.argmax(warm)), f.shape)
    jmin, imin = np.unravel_index(int(np.argmin(cold)), f.shape)
    off = 0.0 if nodes else 0.5

    def pos(j, i):
        return ((i + off) * dx * 1000.0, (j + off) * dy * 1000.0)

    out = {"tmax": float(f[jmax, imax]), "tmin": float(f[jmin, imin]), "pmax": pos(jmax, imax), "pmin": pos(jmin, imin)}
    if hot is not None:
        out["tmax"], out["pmax"] = float(hot[0]), (float(hot[1][0]), float(hot[1][1]))
    return out
