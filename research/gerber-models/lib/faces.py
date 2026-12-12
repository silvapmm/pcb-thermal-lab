#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file faces.py
@brief The import path of the research from the masks to the program: a `pcbthermal.Problem` for the imported board, the face conductances of every copper layer (every mapping of `METHODS`), and the program's own finite-volume network solved with them.
@details Phase 2 of the Gerber research (reading is phase 1, `research/gerber-import/lib/importer.py`). Stage 0 of `INTEGRATION.md` as research code (nothing in `pcbthermal/` is changed, the program is only imported):
         1. `to_problem` makes the program's `Problem` (size, number of layers, one `Via` per plated hole, the heater given by the caller); the copper is not given as zones.
         2. `layer_sheets` and `layer_faces` turn the masks into the sheet conductance of every pixel (the program's own two-phase formula) and into the face conductances of the cells (any mapping of `METHODS`).
         3. `solve_faces` runs the program's `fvm.Network` with those faces (a subclass that only replaces the lateral couplings of every layer, the vertical couplings, vias and losses are the program's);
            `solve_today` runs the program as it is, with one zone per cell whose fill is the copper fraction (what an import as a fill gives); `solve_fine` runs the program on the pixel grid, the reference.
         Limits: a rectangular board, plated holes become open barrels of the hole's diameter (a component lead is not modelled), one heater, steady state, no blocks.
         The names of the reading step are re-exported so that a study needs one import.
"""

import numpy as np
import scipy.sparse as sp

from pcbthermal import fvm, laminate
from pcbthermal.model import Problem

import conduction as cd
from importer import ImportedBoard, import_board, roles_of_downloaded      # noqa: F401  (re-exported)


def to_problem(ib, heater, thickness_mm=1.6, copper_um=35.0, h_face=10.0):
    """!
    @brief The program's Problem for the imported board: size, layers, one via per plated hole, one heater; no zones (the copper enters through the face conductances).
    @param ib Imported board.
    @param heater Dict with layer (1 = top), x, y (centre, board coordinates, mm), size (mm, square) and power (W).
    @param thickness_mm Board thickness (mm).
    @param copper_um Copper thickness of every layer (micrometres).
    @param h_face Heat transfer coefficient of the top and bottom faces (W/m2K).
    @return pcbthermal.Problem.
    """
    p = Problem.new(width_mm=ib.width, height_mm=ib.height, layers=max(len(ib.layers), 1), thickness_mm=thickness_mm, copper_um=copper_um, h_top=h_face, h_bottom=h_face, h_side=None)
    for r in ib.holes:
        p.add_via(r["bx"], r["by"], diameter=max(r["d"], 0.1))
    s = heater["size"] / 2.0
    p.add_heater(heater["layer"], heater["power"], rect=(heater["x"] - s, heater["y"] - s, heater["x"] + s, heater["y"] + s))
    return p


def phases(problem, layer=0):
    """!
    @brief The two phase conductances of the program's formula S = f k_cu t_cu + k_lam (slab - f t_cu) for one layer.
    @param problem Problem.
    @param layer Layer index (0 = top).
    @return Tuple (copper phase, laminate phase) in W/K.
    """
    b = problem.board
    k_lam, slab, tc = b.layer_laminate()[0][layer], b.slab_thicknesses()[layer], b.copper_thickness[layer]
    lam = laminate.nodes(b)
    if lam is not None:
        # A one-layer board: the copper node holds the copper and half a laminate gap; the rest of the laminate is in the program's laminate nodes
        # (laminate.py). Using the whole thickness here would count that laminate twice in the plane (review finding).
        slab = lam.copper_slab
    return b.materials.k_copper * tc + k_lam * (slab - tc), k_lam * slab


def layer_sheets(ib, problem, kind="coverage"):
    """!
    @brief The sheet conductance of every pixel of every layer, rows from the bottom (y up), as the program's grid.
    @param ib Imported board.
    @param problem Problem (for the phases).
    @param kind "coverage" (grey-level mask) or "binary".
    @return List of arrays (rows, cols), one per layer, top first.
    """
    out = []
    for l, ly in enumerate(ib.layers):
        a, b = phases(problem, l)
        m = ly[kind].astype(float)
        out.append((b + m * (a - b))[::-1])
    return out


METHODS = ("fill", "geometric", "bruggeman", "hs_lower", "hs_upper", "wiener_low", "wiener_up", "lambda", "cell_problem", "flow")


def layer_faces(sheets, ib, problem, method="flow"):
    """!
    @brief The face conductances of the cells of every layer.
    @param sheets List of pixel sheet conductance arrays.
    @param ib Imported board.
    @param problem Problem (for the phases).
    @param method One of METHODS: "fill" (the program's own formula, arithmetic fraction), "geometric", "bruggeman", "hs_lower", "hs_upper" (from the fraction alone); "wiener_low", "wiener_up", "lambda" (lambda 0.5), "cell_problem" (from the pixels, directional cell values); "flow" (flow-based faces, Sampson's method).
    @return List of (gx, gy) per layer.
    @throws ValueError If the method is not known.
    """
    if method not in METHODS:
        raise ValueError(f"unknown mapping {method!r}; known: {', '.join(METHODS)}")
    n = int(round(ib.cell / ib.pix))
    out = []
    for l, S in enumerate(sheets):
        a, b = phases(problem, l)
        if method == "flow":
            out.append(cd.dual_faces(S, n, 0))
            continue
        blk = cd.cell_blocks(S, n)
        if method == "lambda":
            sx, sy = cd.map_lambda(blk, 0.5)
        elif method in ("wiener_low", "wiener_up"):
            lx, ly, ux, uy = cd.map_bounds(blk)
            sx, sy = (lx, ly) if method == "wiener_low" else (ux, uy)
        elif method == "cell_problem":
            sx, sy = cd.map_cell_problem(blk)
        else:
            f = ((blk - b) / (a - b)).mean(axis=(2, 3))
            if method == "fill":
                sx = sy = cd.map_power(f, 1.0, a, b)
            elif method == "geometric":
                sx = sy = cd.map_power(f, 0.0, a, b)
            elif method == "bruggeman":
                sx = sy = cd.map_bruggeman(f, a, b)
            else:
                sx = sy = cd.map_hashin_shtrikman(f, "lower" if method == "hs_lower" else "upper", a, b)
        out.append(cd.faces_from_cells(sx, sy))
    return out


class FaceNetwork(fvm.Network):
    """!@brief The program's network with the lateral face conductances of every layer given from outside; vertical couplings, vias, losses and sources are the program's."""

    def set_faces(self, faces):
        """!
        @brief Replace the lateral couplings of the board layers and assemble.
        @param faces List of (gx, gy) per board layer, shapes (ny, nx - 1) and (ny - 1, nx), W/K.
        @return None.
        """
        self._faces = faces
        self.K = self._assemble()

    def _assemble(self):
        """!
        @brief The program's assembly with the lateral couplings of the copper layers replaced.
        @details Every other node layer (the laminate nodes of a one-layer board, laminate.py) keeps the program's own lateral couplings (harmonic mean of S),
                 and the program's extra links (laminate nodes, block contacts) are kept. Before the review this method coupled only the layers given in
                 `faces` and dropped the extra links, so on the program with laminate nodes the laminate layers floated and the matrix was singular (NaN).
        @return Sparse matrix.
        """
        L, ny, nx = self.nl, self.ny, self.nx
        nb = self.n_board
        idx = np.arange(L * ny * nx).reshape(L, ny, nx)
        rows, cols, vals = [], [], []
        faces = list(self._faces)
        for l in range(len(faces), L):
            # Layers with no given faces: the program's formula (harmonic mean of the two cells, face width over distance)
            faces.append((self._harmonic(self.S[l, :, :-1], self.S[l, :, 1:]) * self.dy / self.dx,
                          self._harmonic(self.S[l, :-1, :], self.S[l, 1:, :]) * self.dx / self.dy))

        def couple(a_idx, b_idx, g):
            a, bb, gg = a_idx.ravel(), b_idx.ravel(), g.ravel()
            keep = gg > 0
            a, bb, gg = a[keep], bb[keep], gg[keep]
            rows.extend([a, bb, a, bb])
            cols.extend([a, bb, bb, a])
            vals.extend([gg, gg, -gg, -gg])

        for l, (gx, gy) in enumerate(faces):
            couple(idx[l, :, :-1], idx[l, :, 1:], gx)
            couple(idx[l, :-1, :], idx[l, 1:, :], gy)
        if nb > 1:
            couple(idx[:nb - 1], idx[1:nb], self.gz)
        for a_layer, b_layer, g in getattr(self, "extra_links", []):     # laminate nodes and block contacts of the program
            couple(idx[a_layer], idx[b_layer], g)
        if getattr(self, "via_blocks", None):
            # From the mean-potential via of the program (viawell.py) the barrels are no longer in gz but in via_blocks: without these entries the vias vanish
            from pcbthermal import viawell
            vr, vc, vv = viawell.matrix_entries(self.via_blocks, idx)
            rows.extend(vr)
            cols.extend(vc)
            vals.extend(vv)
        n = L * ny * nx
        rows.append(np.arange(n))
        cols.append(np.arange(n))
        vals.append(self.g_amb.ravel())
        return sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()


def add_film_through_half_copper(net, ib, problem, kind="binary"):
    """!
    @brief Put the face films of the outer copper layers through the half copper layer, as the program does since fix/face-film-half-slab (docs/theory.md 1.2a).
    @details The face network is built from a problem with no zones, so the program's own constructor sees no copper and keeps the plain h. The program's film of a cell is
             `f h_eff + (1 - f) h` with `h_eff = 1/(1/h + t_cu/(2 k_cu))` (`Board.face_film_h`) and `f` the copper fraction of the cell of the outer layer; this adds the
             difference to `g_top`, `g_bottom` and `g_amb` of the network with the fraction of the mask, which is the fill that the program run with one zone per cell has.
    @param net FaceNetwork (modified in place).
    @param ib Imported board.
    @param problem Problem.
    @param kind "binary" or "coverage" mask the fraction is taken from.
    @return None.
    """
    b = problem.board
    n = int(round(ib.cell / ib.pix))
    nb = len(ib.layers)
    # (layer whose copper fraction is read, coefficient, array, row of the array): the top film on layer 0, the bottom film on the last copper layer; a one-layer board has the
    # bottom film on its last laminate node (laminate.py), with the half copper of its layer in series, so the row is the last of the network and the fraction is that of layer 0
    for layer, h, arr, row in ((0, b.h_top, net.g_top, 0), (nb - 1, b.h_bottom, net.g_bottom, nb - 1 if nb > 1 else net.g_bottom.shape[0] - 1)):
        f = cd.cell_blocks(ib.layers[layer][kind].astype(float)[::-1], n).mean(axis=(2, 3))
        f = np.where(f > 1e-6, f, 0.0)                 # the zones of solve_today are added only above 1e-6
        delta = (b.face_film_h(h, layer, f) - h) * net.dx * net.dy * net.cover
        arr[row] += delta
        net.g_amb[row] += delta


def solve_faces(ib, problem, faces, kind="binary"):
    """!
    @brief Solve the program's network on the cells of the board with the given faces.
    @param ib Imported board.
    @param problem Problem.
    @param faces List of (gx, gy) per layer.
    @param kind "binary" or "coverage" mask that the face films take the copper fraction from (add_film_through_half_copper).
    @return Temperature rise (layers, ny, nx) in K, rows from the bottom.
    """
    ny, nx = int(round(ib.height / ib.cell)), int(round(ib.width / ib.cell))
    # ladder=False: the face conductances carry the whole laminate in the plane of the copper node (layer_faces); the laminate nodes that the program has built since fix/laminate-nodes
    # would count it twice in the cells with absent copper, and the faces would not see the sheet it moves to them. The earlier network is the one the faces were designed for.
    net = FaceNetwork(problem, nx, ny, assemble=False, ladder=False)
    add_film_through_half_copper(net, ib, problem, kind)
    net.set_faces(faces)
    return net.solve_steady()[0]


def solve_today(ib, problem, kind="binary", rule=True):
    """!
    @brief The program as it is: one zone per cell whose fill is the copper fraction of the cell (the fill-fraction path), solved by the program's own network.
    @param ib Imported board.
    @param problem Problem (it is copied: zones are added to a copy).
    @param kind "binary" or "coverage" mask to take the fractions from.
    @param rule True: the program as it is (laminate nodes of fix/laminate-nodes in the cells with absent copper); False: the network of the earlier versions (the plumbing check of the faces).
    @return Temperature rise (layers, ny, nx) in K, rows from the bottom.
    """
    import copy
    p = copy.deepcopy(problem)
    n = int(round(ib.cell / ib.pix))
    for l, ly in enumerate(ib.layers):
        f = cd.cell_blocks(ly[kind].astype(float)[::-1], n).mean(axis=(2, 3))
        for i in range(f.shape[0]):
            for j in range(f.shape[1]):
                if f[i, j] > 1e-6:
                    p.add_zone(l + 1, rect=(j * ib.cell, i * ib.cell, (j + 1) * ib.cell, (i + 1) * ib.cell), fill=float(f[i, j]))
    ny, nx = int(round(ib.height / ib.cell)), int(round(ib.width / ib.cell))
    return fvm.Network(p, nx, ny, ladder=rule).solve_steady()[0]


def solve_fine(ib, problem, kind="binary"):
    """!
    @brief The reference: the program's network on the pixel grid with the sheet conductance of every pixel.
    @param ib Imported board.
    @param problem Problem.
    @param kind "binary" or "coverage" mask.
    @return Temperature rise (layers, rows, cols) in K at the pixel grid, rows from the bottom.
    """
    ny, nx = int(round(ib.height / ib.pix)), int(round(ib.width / ib.pix))
    # ladder=False: the sheet of every pixel already holds the laminate (layer_sheets); with the program's laminate nodes it would be counted again in the pixels with absent copper
    net = fvm.Network(problem, nx, ny, assemble=False, ladder=False)
    for l, S in enumerate(layer_sheets(ib, problem, kind)):
        net.S[l] = S * net.cover
    net.K = net._assemble()
    return net.solve_steady()[0]


def block_mean(field_px, ib):
    """!
    @brief Average a pixel-grid field over the cells.
    @param field_px Array (layers, rows, cols) on the pixel grid.
    @param ib Imported board.
    @return Array (layers, cell rows, cell cols).
    """
    n = int(round(ib.cell / ib.pix))
    L, ny, nx = field_px.shape
    return field_px.reshape(L, ny // n, n, nx // n, n).mean(axis=(2, 4))
