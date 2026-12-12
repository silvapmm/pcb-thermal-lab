#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file make_diagrams.py
@brief Pictures for the theory (folder research/theory) of every model of `docs/theory.md` and for the models and analyses that are planned (`docs/versions.md` "Planned"): what each equation or method does, drawn.
@details Pure drawing and textbook formulas (no program, no data); the numbers quoted are those of `docs/theory.md`, `docs/versions.md` "Planned" and `docs/research.md`. Curves that are only
         illustrative (shape, not value) say so in their caption. Writes figures/fig_01 to fig_30 and fig_38, fig_39, fig_41, fig_44 to fig_47, fig_49 to fig_52 (the diagrams of the rewrite of the theory; the mesh picture of the FEM is drawn from the program's own mesh by make_fig_fem_mesh.py).
         Optional arguments: the numbers of the figures to draw (`... make_diagrams.py 38 39`), the others are left as they are.
         Run: .venv/bin/python research/theory/scripts/make_diagrams.py (from the repository root).
"""

import sys
from pathlib import Path

import numpy as np
from matplotlib.patches import Circle, Polygon, Rectangle

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import diagram_kit as dk                                           # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "figures"
CU = "#c97a2b"


def fvm_cell(path):
    """!
    @brief Draw the cell-centred finite volume: the unknown at the centre, the four lateral faces as two half cells in series (harmonic mean), the vertical and ambient conductances, and the matrix row they make (theory section 2).
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.2, 1, 3, ratios=[1.3, 1.1, 0.9])
    a = axs[0]
    a.set_xlim(0, 10); a.set_ylim(0, 8); a.set_aspect("equal")
    for i in range(3):
        for j in range(3):
            a.add_patch(Rectangle((1 + 2.6 * i, 1 + 2.2 * j), 2.6, 2.2, fc="#f3d9b1" if (i, j) != (1, 1) else "#ffe9a8", ec="k"))
            a.plot(2.3 + 2.6 * i, 2.1 + 2.2 * j, "ko", ms=3)
    a.text(4.9, 3.7, "θ(i,j)", ha="center", fontsize=9, fontweight="bold")
    # Arrows across the four faces of the centre cell (x 3.6 to 6.2, y 3.2 to 5.4, centre 4.9, 4.3)
    for (x0, y0, x1, y1, t) in ((5.8, 4.3, 7.0, 4.3, "Gx"), (4.0, 4.3, 2.8, 4.3, "Gx"), (4.9, 5.0, 4.9, 6.1, "Gy"), (4.9, 3.5, 4.9, 2.4, "Gy")):
        dk.arrow(a, x0, y0, x1, y1, color=dk.HEAT, label="")
        a.text((x0 + x1) / 2 + (0.35 if t == "Gy" else 0.0), (y0 + y1) / 2 + (0.0 if t == "Gy" else 0.25), t, ha="center", va="center" if t == "Gy" else "baseline", fontsize=8, color=dk.HEAT)
    a.set_ylim(0, 8.4)
    a.text(5, 8.0, "plan: heat balance of one cell through its four faces", ha="center", fontsize=9, fontweight="bold")
    a = axs[1]
    a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.6, "one face = two half cells in series", ha="center", fontsize=9, fontweight="bold")
    dk.box(a, 0.3, 4.6, 2.0, 1.0, "θ1", "#ffe9a8"); dk.box(a, 7.7, 4.6, 2.0, 1.0, "θ2", "#f3d9b1")
    dk.resistor(a, 2.3, 5.0, 5.1, "Δx/(2 S1 Δy)"); dk.resistor(a, 5.0, 7.7, 5.1, "Δx/(2 S2 Δy)")
    a.text(5, 3.3, "G = 2 S1 S2 / (S1 + S2) · Δy/Δx\nthe harmonic mean: a copper / FR-4 edge\nis a series, not an average", ha="center", fontsize=8.5)
    a.text(5, 1.4, "vertical: Gz = k_th ΔxΔy/d (the vias are mean-potential\ncouplings on a footprint, section 2.6)\nambient: G_amb = h Δx Δy", ha="center", fontsize=8.5)
    a = axs[2]
    a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.6, "the matrix row", ha="center", fontsize=9, fontweight="bold")
    n = 5
    for i in range(n):
        for j in range(n):
            on = abs(i - j) <= 1 or abs(i - j) == 2 and False
            a.add_patch(Rectangle((1.2 + 1.3 * j, 5.4 - 1.0 * i), 1.3, 1.0, fc="#e8e8e8" if not on else ("#f4b6b6" if i == j else "#cfe3f5"), ec="grey", lw=0.5))
    a.text(5, 0.6, "K = D − N: symmetric, positive definite M-matrix\n(D = row sums + ambient; N = face conductances ≥ 0)\nmaximum principle, unique solution, Σ G_amb θ = Σ Q", ha="center", va="top", fontsize=8)
    dk.save(fig, path, "FVM: the balance of a cell, the face as two half cells, the matrix (theory section 2)")


def fdm_nodes(path):
    """!
    @brief Draw the node-centred control volumes of the FDM (full inside, half on an edge, a quarter at a corner) against the cells of the FVM.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(14, 5.0, 1, 2)
    n = 4
    for a, kind in zip(axs, ("fvm", "fdm")):
        a.set_xlim(-0.5, n + 0.5); a.set_ylim(-0.8, n + 0.9); a.set_aspect("equal")
        if kind == "fvm":
            for i in range(n):
                for j in range(n):
                    a.add_patch(Rectangle((i, j), 1, 1, fc="#f3d9b1", ec="k"))
                    a.plot(i + 0.5, j + 0.5, "ko", ms=4)
            a.set_title("FVM: unknown at the cell centre; the board edge is a cell face", fontsize=9)
        else:
            for i in range(n + 1):
                for j in range(n + 1):
                    x0, x1 = max(i - 0.5, 0), min(i + 0.5, n)
                    y0, y1 = max(j - 0.5, 0), min(j + 0.5, n)
                    full = (x1 - x0) * (y1 - y0)
                    col = "#f3d9b1" if full == 1 else ("#cfe3f5" if full == 0.5 else "#f4b6b6")
                    a.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=col, ec="k", lw=0.6))
                    a.plot(i, j, "ko", ms=4)
            a.text(2, -0.6, "orange: full volume · blue: half on an edge · red: a quarter at a corner", ha="center", fontsize=8)
            a.set_title("FDM: unknown at the node; the nodes include the board edge", fontsize=9)
    dk.save(fig, path, "FVM cells and FDM control volumes (theory sections 2 and 3)")


def solid3d(path):
    """!
    @brief Draw the 3D solid: real slabs for each copper layer and several for each laminate gap, a via as a copper rod, a metal block, and the harmonic mean of half-cell resistances (theory section 4).
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(14, 5.2, 1, 2, ratios=[1.6, 1])
    a = axs[0]
    a.set_xlim(0, 12); a.set_ylim(0, 8)
    y = 1.0
    for k in range(3):
        dk.layer(a, 0.5, y, 9, 0.35, CU)
        y += 0.35
        if k < 2:
            for s in range(4):
                dk.layer(a, 0.5, y, 9, 0.38, dk.FR4)
                a.plot([0.5, 9.5], [y, y], color="k", lw=0.3)
                y += 0.38
    a.add_patch(Rectangle((5.0, 1.0), 0.4, y - 1.0, fc=CU, ec="k"))
    a.text(5.2, 0.5, "via: the barrel's copper area (drill), spread on its footprint cells", ha="center", fontsize=8)
    dk.layer(a, 6.8, y, 2.4, 0.18, "#f2d9b0")                         # pad slab: thickness R'' x 1 W/mK, conductivity 1 W/mK
    a.text(9.4, y + 0.09, "pad slab (R'')", fontsize=7, va="center")
    dk.layer(a, 6.8, y + 0.18, 2.4, 0.9, dk.METAL, "metal block: n slabs", size=8)
    a.plot([6.8, 9.2], [y + 0.63, y + 0.63], color="k", lw=0.3)       # Two of the n = round(t / 1 mm) metal slabs
    dk.box(a, 1.6, y, 1.6, 0.4, "heater (power into the copper slab)", "#f4b6b6", size=6)
    a.text(10.2, 3.0, "3 copper layers:\none slab each\n\n4 laminate slabs\nper gap", fontsize=8, va="center")
    a.text(5, 7.4, "section of the structured grid", ha="center", fontsize=9, fontweight="bold")
    a = axs[1]
    a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.4, "conductance of two cells", ha="center", fontsize=9, fontweight="bold")
    dk.box(a, 0.3, 4.6, 2.2, 1.0, "cell 1\n(k1, volume average)", "#cfe3f5", size=7); dk.box(a, 7.5, 4.6, 2.2, 1.0, "cell 2\n(k2)", "#cfe3f5", size=7)
    dk.resistor(a, 2.5, 5.0, 5.1, "half cell 1"); dk.resistor(a, 5.0, 7.5, 5.1, "half cell 2")
    a.text(5, 3.0, "harmonic mean of the half-cell resistances;\nmaterial of a cell = volume average of what it holds\n(the tiled-conductivity method)", ha="center", fontsize=8)
    a.text(5, 0.8, "steady state only; the cost grows with layers × cells;\nrefused above 250 000 unknowns (the other models still run)", ha="center", fontsize=8, style="italic")
    dk.save(fig, path, "3D solid: slabs, a via as a rod, a block, the conductance of two cells (theory section 4)")


def lumped_rings(path):
    """!
    @brief Draw the rings of the Lumped model: the distance of every cell to the footprint cut in geometric rings, the resistor chain with the vertical and ambient conductances, and the superposition of heaters.
    @param path Output file.
    @return None.
    """
    from scipy import ndimage
    fig, axs = dk.canvas(15, 5.0, 1, 3, ratios=[1, 1.2, 1])
    n = 80
    m = np.ones((n, n), bool)
    m[34:46, 28:52] = False                                         # the footprint (distance 0 inside)
    d = ndimage.distance_transform_edt(m)
    edges = np.array([0, 1, 2.5, 5, 9, 15, 25, 45])
    ring = np.digitize(d, edges[1:])
    a = axs[0]
    a.imshow(ring, cmap="YlOrBr_r", origin="lower")
    a.contour(d, levels=edges[1:], colors="k", linewidths=0.5)
    a.text(40, 40, "heater\n(ring 0)", ha="center", va="center", fontsize=8)
    a.set_title("rings by distance from the footprint", fontsize=9)
    a = axs[1]
    a.set_xlim(0, 12); a.set_ylim(0, 6)
    dk.box(a, 0.2, 2.6, 1.4, 0.8, "ring 0", "#f4b6b6", size=8)
    for k in range(1, 4):
        dk.resistor(a, 1.6 + 2.6 * (k - 1), 3.4 + 2.6 * (k - 1), 3.0, f"R{k}")
        dk.box(a, 3.4 + 2.6 * (k - 1), 2.6, 1.0 if k < 3 else 0.9, 0.8, f"ring {k}", "#f3d9b1", size=8)
        dk.arrow(a, 3.9 + 2.6 * (k - 1), 2.6, 3.9 + 2.6 * (k - 1), 1.3, color=dk.BLUE)
    a.text(6, 0.7, "each ring: vertical Gz and ambient conductance to ground\n(vias, heatsinks, edges enter at their real positions);\nrings narrower than a cell are merged", ha="center", fontsize=8)
    a.text(6, 5.3, "lateral resistance between ring means:\nheat crosses the offset contours", ha="center", fontsize=8.5, fontweight="bold")
    a = axs[2]
    a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.4, "superposition", ha="center", fontsize=9, fontweight="bold")
    for x, c in ((2.4, "#f4b6b6"), (7.2, "#f4b6b6")):
        a.add_patch(Circle((x, 5.0), 1.2, fc=c, ec="k"))
    a.text(2.4, 5.0, "θ_A", ha="center"); a.text(7.2, 5.0, "θ_B", ha="center")
    a.text(4.8, 5.0, "+", fontsize=16, ha="center", va="center")
    dk.arrow(a, 5, 3.6, 5, 2.6)
    a.text(5, 1.6, "linear problem: one small dense system per heater,\nthe board is the sum of the heaters", ha="center", fontsize=8)
    dk.save(fig, path, "Lumped: rings, the resistor chain, superposition of the heaters (theory section 5)")


def analytic_modes(path):
    """!
    @brief Draw the cosine modes of the Analytic model, the convergence of the series for a rectangular source, and the tiles of the local via and heatsink corrections.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.0, 1, 3)
    x = np.linspace(0, 1, 120)
    X, Y = np.meshgrid(x, x)
    sub = axs[0].inset_axes([0, 0, 1, 1]); axs[0].axis("off")
    sub.axis("off")
    for k, (m, n) in enumerate(((1, 0), (0, 1), (1, 1), (2, 1))):
        ia = axs[0].inset_axes([0.02 + 0.5 * (k % 2), 0.55 - 0.5 * (k // 2), 0.44, 0.40])
        ia.imshow(np.cos(m * np.pi * X) * np.cos(n * np.pi * Y), cmap="RdBu_r", origin="lower")
        ia.set_xticks([]); ia.set_yticks([]); ia.set_title(f"mode ({m},{n})", fontsize=8)
    axs[0].text(0.5, 1.06, "the board as a sum of cosines (insulated edges)", ha="center", fontsize=9, fontweight="bold", transform=axs[0].transAxes)
    axs[0].text(0.5, -0.04, "each mode decouples: (S κ_mn² + h) a_mn = q_mn on one layer; A_mn a_mn = q_mn on N_L layers", ha="center", fontsize=8, transform=axs[0].transAxes)
    a = axs[1]
    a.axis("on")
    src = (x > 0.4) & (x < 0.6)
    for M, col in ((2, "#1f77b4"), (5, "#2ca02c"), (20, "#d62728")):
        th = np.zeros_like(x)
        for m in range(M + 1):
            q = (1 if m == 0 else 2 * (np.sin(m * np.pi * 0.6) - np.sin(m * np.pi * 0.4)) / (m * np.pi))
            th += q * np.cos(m * np.pi * x) / (1.0 + 400 * (m * np.pi / 10) ** 2 / 100)
        a.plot(x, th, color=col, label=f"{M + 1} modes")
    a.legend(fontsize=8); a.set_xlabel("position along the board (fraction)"); a.set_ylabel("temperature rise (arbitrary units)")
    a.set_title("the series for a strip source: few modes, the smooth part\n(illustrative shape)", fontsize=9)
    a.grid(alpha=0.3)
    a = axs[2]
    a.set_xlim(0, 10); a.set_ylim(0, 8)
    for i in range(6):
        for j in range(6):
            col = "#f3d9b1"
            if (i, j) == (2, 3): col = "#cfe3f5"
            if (i, j) in ((4, 1), (4, 2)): col = "#b9c4cc"
            a.add_patch(Rectangle((1 + 1.3 * i, 0.8 + 1.0 * j), 1.3, 1.0, fc=col, ec="grey", lw=0.6))
    a.text(3.6, 4.4, "via", ha="center", fontsize=8); a.text(6.9, 2.4, "heatsink", ha="center", fontsize=7)
    a.text(5, 7.4, "tiles: the local corrections", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 0.1, "uniform solution + Green-function (Woodbury) update\nonly on the tiles with a via or a heatsink", ha="center", fontsize=8)
    dk.save(fig, path, "Analytic: modes, convergence of the series, tiles for vias and heatsinks (theory section 6)")


def theta_method(path):
    """!
    @brief Plot the amplification factor of the theta method against the product of rate and step (why implicit Euler and Crank-Nicolson are stable), and the geometric stages of the time step.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(14, 4.8))
    z = np.logspace(-2, 3, 400)
    a = axs[0]
    a.semilogx(z, np.exp(-z), "k", lw=2, label="exact exp(−λΔt)")
    a.semilogx(z, 1 / (1 + z), color="#1f77b4", label="implicit Euler (ϑ = 1)")
    a.semilogx(z, (1 - 0.5 * z) / (1 + 0.5 * z), color="#d62728", label="Crank-Nicolson (ϑ = 1/2)")
    a.semilogx(z, 1 - z, "--", color="grey", label="explicit Euler (ϑ = 0): unstable above 2")
    a.axhline(0, color="k", lw=0.5); a.axhline(-1, color="k", lw=0.5, ls=":")
    a.set_ylim(-1.5, 1.1)
    a.set_xlabel("λ Δt (rate of the mode × time step)"); a.set_ylabel("factor per step")
    a.set_title("every mode is multiplied by a factor of modulus below 1\n(implicit Euler: robust; Crank-Nicolson: second order, rings at large steps)", fontsize=9)
    a.legend(fontsize=8); a.grid(alpha=0.3, which="both")
    a = axs[1]
    r, per = 3, 4
    dts = [0.01 * r ** j for j in range(10)]
    t = 0.0
    for j, dt in enumerate(dts):
        for _ in range(per):
            a.plot([t, t + dt], [j, j], "-", color="#1f77b4", lw=3)
            a.plot([t, t], [j - 0.2, j + 0.2], "k-", lw=0.8)
            t += dt
    a.set_xscale("log"); a.set_xlim(0.008, t * 1.5)
    a.set_xlabel("time (arbitrary units)"); a.set_ylabel("stage j")
    a.set_title("step responses: stages with Δt_j = Δt₀ r^j (r = 3, four steps per stage)\none LU factorisation per stage; fine steps early, coarse late", fontsize=9)
    a.grid(alpha=0.3, which="both")
    dk.save(fig, path, "Time stepping: the theta method and the geometric stages (theory section 2)")


def heat_transfer(path):
    """!
    @brief Draw the heat transfer coefficients: a board face losing heat by convection and radiation, the way each depends on the temperature (illustrative shapes) and the Picard loop that finds them.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(15, 5.0))
    gs = fig.add_gridspec(1, 3, width_ratios=[1, 1.1, 1])
    a = fig.add_subplot(gs[0]); a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    dk.layer(a, 1, 2.0, 8, 0.5, dk.FR4, "board", size=9)
    for x in (2.5, 5, 7.5):
        dk.arrow(a, x, 2.7, x, 5.2, color=dk.HEAT)
        dk.arrow(a, x + 0.5, 2.7, x + 0.9, 5.4, color="#e377c2", style="->")
    a.text(5, 6.2, "convection (arrows up)", ha="center", fontsize=8.5, color=dk.HEAT)
    a.text(5, 5.7, "radiation (to the surroundings)", ha="center", fontsize=8.5, color="#e377c2")
    a.text(5, 1.0, "h_face = h_convection + h_radiation\nper face, from the mean face temperature", ha="center", fontsize=8.5)
    a.text(5, 7.4, "one coefficient per face", ha="center", fontsize=9, fontweight="bold")
    a = fig.add_subplot(gs[1])
    dT = np.linspace(1, 80, 100)
    a.plot(dT, 1.3 * dT ** 0.25, color=dk.HEAT, label="natural convection ∝ ΔT^¼ (general form; laminar optional)")
    Ta = 298.15
    Ts = Ta + dT
    a.plot(dT, 0.9 * 5.67e-8 * (Ts ** 2 + Ta ** 2) * (Ts + Ta), color="#e377c2", label="radiation, emissivity 0.9")
    a.set_xlabel("face temperature above the ambient (K)"); a.set_ylabel("h (W/m²K)")
    a.set_title("both grow with the temperature (illustrative values):\na constant h overstates the rise at high power and understates it at low power", fontsize=9)
    a.legend(fontsize=8); a.grid(alpha=0.3)
    a = fig.add_subplot(gs[2]); a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    dk.box(a, 2.5, 6.4, 5, 1.0, "guess h per face", "#cfe3f5")
    dk.box(a, 2.5, 4.4, 5, 1.0, "solve the board (any model)", "#cfe3f5")
    dk.box(a, 2.5, 2.4, 5, 1.0, "mean face temperature → new h", "#cfe3f5")
    dk.box(a, 2.5, 0.4, 5, 1.0, "h changed less than the tolerance?\nyes: done", "#e8e8e8", size=7)
    for y in (6.4, 4.4, 2.4):
        dk.arrow(a, 5, y, 5, y - 0.6)
    a.annotate("", (8.4, 6.9), (8.4, 0.9), arrowprops={"arrowstyle": "->", "connectionstyle": "arc3,rad=-0.4", "color": "grey"})
    a.text(9.3, 4, "no: again", rotation=90, va="center", fontsize=8, color="grey")
    a.text(5, 7.7, "Picard loop (outside the models)", ha="center", fontsize=9, fontweight="bold")
    dk.save(fig, path, "Heat transfer coefficients: two mechanisms, their growth, the loop (theory section 8)")


def part_runaway(path):
    """!
    @brief Plot the fixed point of the power that depends on temperature (stable intersection and thermal runaway), with the series chain of the junction above the pad.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.8), gridspec_kw={"width_ratios": [1, 1.2, 1.2]})
    a = axs[0]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    dk.layer(a, 1, 1.0, 8, 0.35, CU); dk.layer(a, 1, 1.35, 8, 1.0, dk.FR4)
    dk.box(a, 3.0, 2.6, 4, 0.9, "package", "#d9d9d9"); dk.box(a, 4.2, 3.6, 1.6, 0.6, "junction", "#f4b6b6", size=7)
    dk.arrow(a, 5, 3.6, 5, 2.4, color=dk.HEAT, label="")
    a.text(5.4, 2.0, "P Θ_part", fontsize=8, color=dk.HEAT)
    a.text(5, 5.2, "Tj = T_pad,max + P Θ_part", ha="center", fontsize=9)
    a.text(5, 0.2, "Θ_part must be junction-to-pad:\nθJA and θJB would count the\nmaker's board twice", ha="center", fontsize=8, va="top")
    a.text(5, 7.4, "worst case: all the power enters the board", ha="center", fontsize=8.5, fontweight="bold")
    P0, alpha, Ta = 10.0, 0.004, 25.0
    T = np.linspace(25, 260, 200)
    for a_, R, ttl in ((axs[1], 10.0, "stable: αR P₀ < 1"), (axs[2], 30.0, "runaway: αR P₀ ≥ 1")):
        P_of_T = P0 * (1 + alpha * (T - 25))
        a_.plot(T, P_of_T, color=dk.HEAT, label="power P(Tj) = P₀[1 + α(Tj − 25)]")
        a_.plot(T, (T - Ta) / R, color=dk.BLUE, label="what the board removes: (Tj − T_amb)/R")
        if alpha * R * P0 < 1:
            Tf = Ta + R * P0 / (1 - alpha * R * P0) * 1.0
            a_.plot(Tf, (Tf - Ta) / R, "ko"); a_.annotate("fixed point\nΔT = P₀R/(1 − αP₀R)", (Tf, (Tf - Ta) / R), (Tf - 110, (Tf - Ta) / R + 9), fontsize=8, arrowprops={"arrowstyle": "->"})
        else:
            a_.text(40, 22, "no intersection: the power grows\nfaster than the board removes it", fontsize=8)
        a_.set_ylim(0, 30); a_.set_xlabel("junction temperature (°C)"); a_.set_ylabel("power (W)")
        a_.set_title(ttl + " (illustrative numbers)", fontsize=9); a_.legend(fontsize=7, loc="lower right"); a_.grid(alpha=0.3)
    dk.save(fig, path, "Parts: the junction in series, and the fixed point of a power that grows with temperature (theory section 9)")


def profile_decision(path):
    """!
    @brief Draw the power profile logic: a square wave with the response of the hottest point, the oscillation in °C, and the average-or-resolve decision against the shared threshold.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.8))
    t = np.linspace(0, 6, 1200)
    per, duty = 1.0, 0.3
    P = ((t % per) < duty * per).astype(float)
    tau = 0.8
    dt = t[1] - t[0]
    th = np.zeros_like(t)
    for i in range(1, len(t)):
        th[i] = th[i - 1] + dt * (P[i] - th[i - 1]) / tau
    a = axs[0]
    a.plot(t, P, color=dk.HEAT, label="power P(t): square wave")
    a.plot(t, th, color=dk.BLUE, label="hottest point (first-order response)")
    a.axhline(duty, color="grey", ls="--", lw=0.8, label="average power")
    a.set_xlabel("time (periods)"); a.set_ylabel("arbitrary units"); a.legend(fontsize=7)
    a.set_title("the temperature oscillates around the average; the start is the steady\nstate of the average power (illustrative first-order response)", fontsize=8.5)
    a.grid(alpha=0.3)
    a = axs[1]
    osc = np.array([0.15, 0.3, 0.45, 1.2, 2.6, 4.0])
    cum = np.cumsum(osc)
    thr = 1.0
    cols = ["#2ca02c" if c <= thr else "#d62728" for c in cum]
    a.bar(range(len(osc)), osc, color=cols)
    a.plot(range(len(osc)), cum, "ko-", label="cumulative oscillation")
    a.axhline(thr, color="k", ls="--"); a.text(5.2, thr + 0.1, "threshold (1 °C default)", ha="right", fontsize=8)
    a.set_xlabel("heaters sorted by oscillation"); a.set_ylabel("oscillation (°C), illustrative")
    a.set_title("green: averaged (smallest first while the budget lasts)\nred: resolved in time", fontsize=8.5)
    a.legend(fontsize=7); a.grid(alpha=0.3)
    a = axs[2]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    for k, (per_, c) in enumerate(((2, "#cfe3f5"), (3, "#f3d9b1"))):
        for j in range(12 // per_):
            a.add_patch(Rectangle((1 + j * per_ * 0.7, 6.3 - 1.4 * k), per_ * 0.7 * 0.5, 0.7, fc=c, ec="k", lw=0.5))
    a.text(5, 7.6, "window = least common multiple of the periods", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 3.0, "windows repeat until peak and valley change\nby less than 0.1 °C; step Δt = a tenth of the\nshortest stretch; the power of a step is\nthe exact mean of the profile over the step", ha="center", fontsize=8.5)
    a.text(5, 0.6, "one-shot tables are always resolved", ha="center", fontsize=8, style="italic")
    dk.save(fig, path, "Power profiles: the response, the average-or-resolve decision, the window (theory section 10)")


def metal_block(path):
    """!
    @brief Draw the metal block of theory section 7: heat enters only where the block overlaps copper, the laminate in series elsewhere, the fin efficiency, and the Schur complement tile idea of the Lumped and Analytic equivalents.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.0, 1, 3)
    a = axs[0]; a.set_xlim(0, 10); a.set_ylim(0, 8)
    dk.layer(a, 0.5, 1.5, 9, 0.3, CU); dk.layer(a, 0.5, 1.8, 9, 0.7, dk.FR4)
    dk.layer(a, 3.0, 2.5, 4.0, 0.2, "#f3d9b1", "interface sheet", size=6)
    dk.layer(a, 3.0, 2.7, 4.0, 1.0, dk.METAL, "metal block", size=8)
    for x in (3.4, 4.2, 5.0, 5.8, 6.5):
        dk.layer(a, x, 3.7, 0.2, 1.4, dk.METAL)
    dk.arrow(a, 5, 1.5, 5, 0.6, color=dk.HEAT)
    a.text(5, 7.4, "block on the board", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 6.2, "copper under the block: the heat goes up through\nthe interface; elsewhere through the laminate\n(intersection of the planes)", ha="center", fontsize=7.5)
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.4, "plate fin", ha="center", fontsize=9, fontweight="bold")
    dk.layer(a, 3.0, 0.8, 0.5, 5.0, dk.METAL)
    a.plot([3.25, 3.25], [0.8, 5.8], "k:", lw=0.8)
    for y, w in ((1.0, 1.0), (2.2, 0.8), (3.4, 0.55), (4.6, 0.35)):
        dk.arrow(a, 3.5, y + 0.2, 3.5 + w * 2.0, y + 0.2, color=dk.HEAT, width=1.2)
    a.text(5.8, 0.4, "heat to the air per height falls\nwith the temperature along the fin", ha="center", fontsize=8)
    a.text(7.4, 4.0, "η = tanh(mL)/(mL)", fontsize=11)
    a.text(7.4, 3.2, "no channel choking between\nthe fins (a warning)", fontsize=8)
    a = axs[2]; a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.4, "Lumped / Analytic: keep the lateral conduction", ha="center", fontsize=9, fontweight="bold")
    dk.box(a, 0.5, 4.8, 3.9, 1.4, "Lumped: the block is one\nmore layer of the ring network", "#cfe3f5", size=8)
    dk.box(a, 5.6, 4.8, 3.9, 1.4, "Analytic: Schur complement\non the tile graph of the\nGreen-function correction", "#cfe3f5", size=8)
    a.text(5, 2.8, "one equivalent coefficient (an isothermal block) is not enough:\nthe block spreads the heat of the pad centre to the whole pad", ha="center", fontsize=8.5)
    dk.save(fig, path, "Metal blocks: the block on the board, a plate fin, the equivalents of the Lumped and Analytic models (theory section 7)")


def foster_chain(path):
    """!
    @brief Plan: draw the package's thermal impedance Zth(t), the Foster RC chain that reproduces it, and a pulse train read from it (roadmap, "Component element").
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.8), gridspec_kw={"width_ratios": [1.2, 1, 1.2]})
    t = np.logspace(-4, 2, 300)
    R = [0.5, 1.0, 2.0]
    tau = [0.003, 0.1, 5.0]
    Z = sum(r * (1 - np.exp(-t / ta)) for r, ta in zip(R, tau))
    a = axs[0]
    a.loglog(t, Z, "k", lw=2, label="Zth(t) = Σ Ri (1 − e^(−t/τi))")
    for r, ta, c in zip(R, tau, ("#d62728", "#2ca02c", "#1f77b4")):
        a.loglog(t, r * (1 - np.exp(-t / ta)), color=c, lw=1, ls="--", label=f"stage τ = {ta} s")
    a.set_xlabel("time (s)"); a.set_ylabel("K/W (illustrative)"); a.legend(fontsize=7); a.grid(alpha=0.3, which="both")
    a.set_title("what the datasheet curve is", fontsize=9)
    a = axs[1]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.4, "Foster chain (series of R ∥ C)", ha="center", fontsize=9, fontweight="bold")
    for k in range(3):
        x = 0.8 + 2.9 * k
        a.plot([x, x + 0.4], [5.0, 5.0], "k"); a.plot([x + 0.4, x + 0.4], [4.2, 5.8], "k"); a.plot([x + 2.0, x + 2.0], [4.2, 5.8], "k")
        a.plot([x + 0.4, x + 2.0], [5.8, 5.8], "k"); a.plot([x + 0.4, x + 2.0], [4.2, 4.2], "k")
        a.add_patch(Rectangle((x + 0.8, 5.6), 0.8, 0.4, fc="w", ec="k")); a.text(x + 1.2, 6.2, f"R{k + 1}", ha="center", fontsize=8)
        a.plot([x + 0.8, x + 0.8, x + 1.6, x + 1.6], [4.2, 3.6, 3.6, 4.2], "k", lw=0)
        a.plot([x + 1.0, x + 1.0], [3.5, 4.0], "k"); a.plot([x + 1.4, x + 1.4], [3.5, 4.0], "k")
        a.text(x + 1.2, 3.0, f"C{k + 1}", ha="center", fontsize=8)
        a.plot([x + 2.0, x + 2.9], [5.0, 5.0], "k")
    a.text(5, 1.6, "stages are mathematical, not physical places;\nthe sum reproduces the curve at the junction only", ha="center", fontsize=8)
    a = axs[2]
    tt = np.linspace(0, 6, 1200)
    P = ((tt % 2.0) < 0.5).astype(float)
    th = np.zeros_like(tt)
    dt = tt[1] - tt[0]
    for i in range(1, len(tt)):
        th[i] = th[i - 1] + dt * (P[i] - th[i - 1]) / 1.2
    a.plot(tt, P, color=dk.HEAT, label="power pulses"); a.plot(tt, th, color=dk.BLUE, label="ΔTj = Zth ∗ P (convolution)")
    a.set_xlabel("time (arbitrary)"); a.legend(fontsize=8); a.grid(alpha=0.3)
    a.set_title("check of the time simulation: ΔTj = Zth(tp, D) · P (illustrative)", fontsize=9)
    dk.save(fig, path, "Planned: junction impedance Zth(t), the Foster chain and a pulse train (roadmap, Component element)")


def heatsink_scaling(path):
    """!
    @brief Plan: draw the heatsink scenarios: the forced-convection factors on θSA (1, 0.31, 0.18, 0.10 at 0, 1, 2.5, 5 m/s), the natural convection scaling with the temperature rise, and the channel between fins (roadmap, heatsink air flow).
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.8), gridspec_kw={"width_ratios": [1, 1, 1.1]})
    a = axs[0]
    v = np.array([0, 1, 2.5, 5]); f = np.array([1, 0.31, 0.18, 0.10])
    a.plot(v, f, "o-", color=dk.BLUE)
    for x, y in zip(v, f): a.text(x + 0.1, y + 0.03, f"{y:g}", fontsize=8)
    a.set_xlim(-0.3, 5.8); a.set_xlabel("air speed (m/s)"); a.set_ylabel("θSA(v) / θSA(natural)"); a.set_title("forced convection: factor from the volumetric guide\n(an estimate: 15 % large heatsink, up to 50 % small)", fontsize=9); a.grid(alpha=0.3)
    a = axs[1]
    dT = np.linspace(10, 80, 50)
    a.plot(dT, (dT / 40) ** -0.25, color=dk.HEAT)
    a.set_xlabel("heatsink rise above the ambient (K)"); a.set_ylabel("θSA / θSA(40 K reference), illustrative")
    a.set_title("natural convection: θSA ∝ ΔT^−0.25\nfrom a reference rise", fontsize=9); a.grid(alpha=0.3)
    a = axs[2]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    dk.layer(a, 0.8, 1.5, 8.4, 0.5, dk.METAL)
    for k, x in enumerate((1.4, 2.8, 4.2, 5.6, 7.0, 8.4)):
        dk.layer(a, x - 0.1, 2.0, 0.2, 3.2, dk.METAL)
    a.annotate("", (2.9, 6.0), (1.5, 6.0), arrowprops={"arrowstyle": "<->"}); a.text(2.2, 6.3, "pitch", ha="center", fontsize=8)
    a.text(5, 7.4, "from the geometry: channel between fins", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 0.5, "too close: the boundary layers meet and choke the flow;\ntoo far: less area. Elenbaas / Bar-Cohen and Rohsenow\ncorrelation: not modelled or validated yet", ha="center", fontsize=8)
    dk.save(fig, path, "Planned: heatsink scenarios, air speed, temperature rise, fin spacing (roadmap, heatsink air flow)")


def virtual_jedec(path):
    """!
    @brief Plan: draw the virtual JEDEC test (the datasheet's own board built in the program, to predict θJA, ΨJT and ΨJB and to recover a missing resistance) and the known-power reference of the Power calculator.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.0, 1, 2)
    a = axs[0]; a.set_xlim(0, 12); a.set_ylim(0, 8)
    dk.box(a, 0.1, 5.4, 2.4, 1.2, "datasheet board\n(layers, copper,\nsize, still air)", dk.COPPER, size=8)
    dk.box(a, 3.2, 5.4, 2.4, 1.2, "build it in\nthe program", "#cfe3f5", size=8)
    dk.box(a, 6.3, 5.4, 2.4, 1.2, "run the models", "#cfe3f5", size=8)
    dk.box(a, 9.4, 5.4, 2.4, 1.2, "θJA, ΨJT, ΨJB", "#f4b6b6", size=8)
    for x in (2.5, 5.6, 8.7): dk.arrow(a, x, 6.0, x + 0.65, 6.0)
    dk.box(a, 6.6, 2.6, 5.2, 1.2, "compare with the datasheet\n(done for CSD17308Q3 and a 2s2p QFN)", "#e8e8e8", size=8)
    dk.arrow(a, 10.6, 5.4, 10.0, 3.9)
    dk.box(a, 0.2, 2.6, 5.2, 1.2, "or: θJA of a stated board\n→ recover a missing package resistance", "#e8e8e8", size=8)
    dk.arrow(a, 7.5, 5.4, 4.0, 3.9)
    a.text(6, 7.4, "virtual JEDEC test", ha="center", fontsize=9, fontweight="bold")
    a.text(6, 1.2, "more datasheet cases need their boards described", ha="center", fontsize=8, style="italic")
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 8)
    import matplotlib.pyplot as plt
    ins = a.inset_axes([0.1, 0.25, 0.84, 0.58]); a.axis("off")
    P = np.linspace(0, 1, 20)
    ins.plot(P, 60 * P, color=dk.BLUE, label="model (copper unknown)")
    ins.plot(P, 75 * P, color=dk.HEAT, label="board (true)")
    ins.plot([0.5], [37.5], "ko"); ins.plot([0.5], [30], "ks")
    ins.annotate("reading at a\nknown power", (0.5, 37.5), (0.05, 55), fontsize=8, arrowprops={"arrowstyle": "->"})
    ins.set_xlabel("power (arbitrary)"); ins.set_ylabel("rise (K, illustrative)"); ins.legend(fontsize=7); ins.grid(alpha=0.3)
    a.text(5, 7.4, "known-power reference (calculator)", ha="center", fontsize=9, fontweight="bold", transform=a.transData)
    a.text(5, 0.0, "the same reading at a known power scales the model line:\n±5 % with ±1 K of reading error against −19 to −27 % without", ha="center", fontsize=8, transform=a.transData)
    dk.save(fig, path, "The virtual JEDEC test (done for two datasheet boards, more cases planned) and the known-power reference (planned)  (roadmap, docs/calculators.md 2.1 and 2.4)")


def import_to_power(path):
    """!
    @brief Plan: draw the import of a KiCad board and a BOM (power by designator onto footprints) and the passive areas as component types (cooled area, fixed-temperature contact, material patch).
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.0, 1, 2)
    a = axs[0]; a.set_xlim(0, 12); a.set_ylim(0, 8)
    dk.box(a, 0.2, 5.6, 2.8, 1.2, ".kicad_pcb\n(outline, zones, tracks,\nvias, stack-up, footprints)", "#cfe3f5", size=7.5)
    dk.box(a, 0.2, 3.4, 2.8, 1.2, "BOM / CSV\nreference, power_w,\nθ, tj_max", "#f3d9b1", size=7.5)
    dk.box(a, 4.4, 4.5, 2.6, 1.4, "match by designator\n(U1, Q3, …)", "#e8e8e8", size=8)
    dk.box(a, 8.4, 4.5, 3.2, 1.4, "Problem: board, copper per\nlayer, vias, parts with power", "#f4b6b6", size=8)
    dk.arrow(a, 3.0, 6.2, 4.4, 5.5); dk.arrow(a, 3.0, 4.0, 4.4, 4.9); dk.arrow(a, 7.0, 5.2, 8.4, 5.2)
    a.text(6, 7.4, "board and power list", ha="center", fontsize=9, fontweight="bold")
    a.text(6, 2.2, "pure-Python S-expression parser, no KiCad needed;\nthe power can also come from a circuit simulation", ha="center", fontsize=8)
    a = axs[1]; a.set_xlim(0, 12); a.set_ylim(0, 8)
    a.add_patch(Rectangle((0.5, 1.5), 11, 5, fc=dk.FR4, ec="k"))
    a.add_patch(Rectangle((1.2, 4.2), 3.2, 1.7, fc="#bfe3ff", ec="k", ls="--")); a.text(2.8, 5.05, "cooled area\n(extra h)", ha="center", fontsize=8)
    a.add_patch(Rectangle((5.2, 4.2), 2.2, 1.7, fc="#b9c4cc", ec="k")); a.text(6.3, 5.05, "contact:\nfixed T", ha="center", fontsize=8)
    a.add_patch(Rectangle((8.2, 4.2), 2.6, 1.7, fc="#f4a6a6", ec="k")); a.text(9.5, 5.05, "material\npatch", ha="center", fontsize=8)
    a.text(6, 7.4, "passive areas as component types", ha="center", fontsize=9, fontweight="bold")
    a.text(6, 0.7, "planned: a component library by part number (θJC, θJB, ψJB, size, mass; processor presets with lid and paste);\nalready in the program: typical θ by package family (library package_theta, Preferences)", ha="center", fontsize=8)
    dk.save(fig, path, "Planned: board and power list import, passive areas, component library by part number (roadmap)")


def multigrid(path):
    """!
    @brief Plan: draw the V-cycle of a multigrid solver (smooth, restrict, solve coarse, prolong, correct), the optional solver that pays above about 500 000 unknowns (roadmap, solvers).
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 4.6, 1, 2, ratios=[1.4, 1])
    a = axs[0]; a.set_xlim(0, 12); a.set_ylim(0, 8)
    pts = [(1, 6.5), (3, 4.8), (5, 3.1), (6, 1.4), (7, 3.1), (9, 4.8), (11, 6.5)]
    for p, q in zip(pts[:-1], pts[1:]):
        dk.arrow(a, p[0], p[1], q[0], q[1], color="#1f77b4" if q[1] < p[1] else "#d62728")
    for k, (x, y) in enumerate(pts):
        a.plot(x, y, "ko")
    labs = ["fine grid\nsmooth", "restrict the residual", "", "coarse grid:\nsolve exactly", "", "prolong the correction", "smooth,\nfinished"]
    for (x, y), t in zip(pts, labs):
        a.text(x, y + 0.5, t, ha="center", fontsize=7.5)
    a.text(6, 7.6, "V-cycle (algebraic multigrid, e.g. pyamg)", ha="center", fontsize=9, fontweight="bold")
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.3, "when it pays", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 4.6, "measured on the example board:\nabove about 500 000 unknowns\n987 000 unknowns: 8.0 s against 12.8 s for CG;\nthe direct solver does not fit in memory", ha="center", fontsize=8.5)
    a.text(5, 1.4, "optional dependency, chosen above a threshold;\ndirect, CG and SOR agree to 2e-8 K", ha="center", fontsize=8, style="italic")
    dk.save(fig, path, "Planned: multigrid, the V-cycle and when it pays (roadmap, solvers)")


def layered_idealisation(path):
    """!
    @brief Draw the layered idealisation of theory section 1.2 on a board section: each copper layer one node, the gap a 1D resistance, outer faces to the air, with the heat balance.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.0, 1, 2, ratios=[1.3, 1])
    a = axs[0]; a.set_xlim(0, 12); a.set_ylim(0, 8)
    ys = [5.4, 3.4, 1.4]
    for k, y in enumerate(ys):
        dk.layer(a, 0.5, y, 8, 0.3, CU, f"copper {k + 1}: one node, S = f k_cu t + k_ip (slab - f t)", size=7)
        if k < 2:
            dk.layer(a, 0.5, y - 1.6, 8, 1.6, dk.FR4)
            dk.resistor(a, 8.7, 10.5, y - 0.7, "gap: d/k_th", size=7)
            a.plot([8.7, 8.7], [y, y - 0.7], "k", lw=0.8); a.plot([8.7, 8.7], [y - 1.6 + 0.3 + 0.3, y - 0.7], "k", lw=0.8)
    dk.arrow(a, 3, 5.9, 3, 7.0, color=dk.HEAT); a.text(3.5, 6.7, "h_top", fontsize=8, color=dk.HEAT)
    dk.arrow(a, 3, 1.4, 3, 0.4, color=dk.HEAT); a.text(3.5, 0.6, "h_bottom", fontsize=8, color=dk.HEAT)
    a.text(6, 7.7, "section: nodes, gaps and faces", ha="center", fontsize=9, fontweight="bold")
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 8)
    a.text(5, 7.3, "what it assumes", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 5.0, "no gradient across a copper layer;\nthe gap is a 1D resistance (no spreading inside it;\nthe 3D solid measures this error);\nthe air coefficients act on the outer layer node;\nwhere copper is absent next to a gap the gap is cut\ninto laminate nodes (section 1.4, laminate.py)", ha="center", fontsize=8.5)
    a.text(5, 2.0, "energy balance: Σ h∫θ dA + edge losses = Σ P\nevery result reports it", ha="center", fontsize=8.5, fontweight="bold")
    dk.save(fig, path, "The layered idealisation: nodes, gaps, faces and the energy balance (theory section 1.2)")


def air_gap(path):
    """!
    @brief Plot the heat transfer coefficient across an air gap under a block that does not touch the board: conduction of still air k/g plus radiation between parallel faces, with the values of the table of docs/research.md R3 and the gap above which natural convection starts.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(14, 4.8), gridspec_kw={"width_ratios": [1, 1.2]})
    a = axs[0]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    dk.layer(a, 0.6, 1.0, 8.8, 0.4, CU); dk.layer(a, 0.6, 1.4, 8.8, 0.9, dk.FR4)
    dk.layer(a, 0.6, 3.6, 8.8, 0.9, dk.METAL, "block", size=8)
    dk.layer(a, 3.4, 2.3, 3.2, 1.3, "#f3d9b1", "interface\n(contact)", size=7)
    for x in (1.3, 2.2, 7.4, 8.3):
        dk.arrow(a, x, 3.55, x, 2.35, color=dk.HEAT, width=1.0)
    a.text(1.8, 4.9, "outside the contact:\nthe board face is not insulated", ha="center", fontsize=8)
    a.annotate("", (0.35, 3.6), (0.35, 2.3), arrowprops={"arrowstyle": "<->"}); a.text(0.15, 2.95, "g", fontsize=9, ha="right")
    a.text(5, 7.4, "a gap g between the board and the block", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 6.2, "h = k_air / g  +  h_rad,   h_rad = 4 sigma T^3 / (1/e1 + 1/e2 - 1)", ha="center", fontsize=8)
    a.text(5, 0.3, "natural convection in the gap only above the critical Rayleigh number (1708):\nconduction rules for gaps up to about 7 mm at 60 K and 12 mm at 20 K", ha="center", fontsize=8)
    a = axs[1]
    g = np.linspace(0.3, 14, 200)
    k = 0.028
    a.loglog(g, k / (g * 1e-3), color=dk.BLUE, label="conduction of still air, k/g (k = 0.028 W/mK)")
    a.loglog(g, k / (g * 1e-3) + 6, color=dk.HEAT, label="+ radiation 6 W/m2K (anodised block, emissivity 0.8)")
    a.loglog(g, k / (g * 1e-3) + 0.7, color="#2ca02c", label="+ radiation 0.7 W/m2K (bare aluminium, emissivity 0.1)")
    for gg, hh in ((0.5, 57), (1, 29), (2, 15), (5, 6)):
        a.plot(gg, hh, "ks", ms=6)
        a.annotate(f"{hh}", (gg, hh), (gg * 1.08, hh * 1.15), fontsize=8)
    a.axvspan(7, 12, color="grey", alpha=0.2)
    a.text(8.0, 40, "natural convection\nstarts here", fontsize=8)
    a.set_xlabel("gap g (mm)"); a.set_ylabel("h across the gap (W/m2K)")
    a.set_title("the gap coefficient (black squares: the values of the table in docs/research.md R3)", fontsize=9)
    a.legend(fontsize=7.5, loc="lower left"); a.grid(alpha=0.3, which="both")
    dk.save(fig, path, "A block that does not touch the board: conduction and radiation across the gap (research notes R3)")


def level_chain(path):
    """!
    @brief Draw the chain of levels of a part with a heatsink on top and a block under the board: junction, package top, interface, heatsink, board, interface, block, with the heat split (docs/research.md R5).
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.4, 1, 2, ratios=[1, 1.15])
    a = axs[0]; a.set_xlim(0, 10); a.set_ylim(0, 9)
    dk.layer(a, 0.5, 1.6, 9, 0.35, CU); dk.layer(a, 0.5, 1.95, 9, 0.8, dk.FR4)
    dk.layer(a, 2.2, 0.9, 5.6, 0.2, "#f3d9b1"); dk.layer(a, 1.4, 0.2, 7.2, 0.7, dk.METAL, "block under the board", size=7)
    dk.box(a, 3.9, 2.9, 2.2, 0.9, "package", "#d9d9d9", size=8); dk.box(a, 4.45, 3.15, 1.1, 0.35, "J", "#f4b6b6", size=7)
    dk.layer(a, 3.9, 3.9, 2.2, 0.15, "#f3d9b1")
    dk.layer(a, 3.6, 4.05, 2.8, 0.8, dk.METAL, "heatsink", size=8)
    for x in (3.8, 4.5, 5.2, 5.9):
        dk.layer(a, x, 4.85, 0.12, 1.1, dk.METAL)
    dk.arrow(a, 5.0, 3.3, 5.0, 3.88, color=dk.HEAT); dk.arrow(a, 5.0, 3.15, 5.0, 2.6, color=dk.HEAT)
    a.text(7.2, 3.4, "up: theta_JC(top)\n+ interface/A + theta_SA", fontsize=7.5)
    a.text(7.2, 2.1, "down: theta, board,\nfaces, block", fontsize=7.5)
    a.text(5, 8.2, "the levels of one part", ha="center", fontsize=9, fontweight="bold")
    a = axs[1]; a.set_xlim(0, 12); a.set_ylim(0, 9)
    a.text(6, 8.4, "the same as a network (every level one conductance)", ha="center", fontsize=9, fontweight="bold")
    dk.box(a, 0.3, 4.0, 1.2, 1.0, "J", "#f4b6b6")
    dk.resistor(a, 1.5, 3.7, 6.6, "theta_JC(top)"); dk.resistor(a, 3.7, 5.9, 6.6, "R''/A"); dk.resistor(a, 5.9, 8.1, 6.6, "theta_SA")
    dk.box(a, 8.7, 6.2, 1.6, 0.8, "air", dk.AIR); a.plot([8.1, 8.7], [6.6, 6.6], "k")   # theta_SA joins the air
    a.plot([0.9, 0.9], [5.0, 6.6], "k"); a.plot([0.9, 1.5], [6.6, 6.6], "k")
    dk.resistor(a, 1.5, 3.7, 2.4, "theta (footprint)"); a.plot([0.9, 0.9], [4.0, 2.4], "k"); a.plot([0.9, 1.5], [2.4, 2.4], "k")
    dk.box(a, 3.7, 2.0, 2.2, 0.8, "board cells", "#cfe3f5"); dk.box(a, 6.4, 2.0, 1.8, 0.8, "faces h", "#cfe3f5")
    # Plain links: the boxes are networks of conductances, and a resistor this short drew like a capacitor
    a.plot([5.9, 6.4], [2.4, 2.4], "k"); dk.box(a, 8.7, 2.0, 1.6, 0.8, "air", dk.AIR); a.plot([8.2, 8.7], [2.4, 2.4], "k")
    dk.arrow(a, 4.8, 2.0, 4.8, 1.2); dk.box(a, 3.7, 0.2, 2.2, 0.9, "interface + block", "#e8e8e8", size=7)
    a.text(8.0, 0.8, "the heat from J splits in the inverse ratio of the two chains;\nthe effects are not additive:\ntop heatsink 37 K, block 9 K, both 40 K (MOSFET example)", fontsize=7.5, ha="center")
    dk.save(fig, path, "Many levels in a chain: package, interface, board, interface, metal (research notes R5; the top path with a junction node is in the program, analysis.part_split)")


def plate_spreading(path):
    """!
    @brief Plot the extra resistance of the base plate of a heatsink under a small source as a share of the top chain, with the values of the table of docs/research.md R8, and draw the section with the spreading in the base.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(14, 4.8), gridspec_kw={"width_ratios": [1, 1.2]})
    a = axs[0]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 8)
    dk.layer(a, 1, 1.5, 8, 0.8, dk.METAL, "base plate", size=8)
    dk.box(a, 4.2, 0.4, 1.6, 0.9, "source", "#f4b6b6", size=8)
    for x0, x1 in ((4.6, 2.2), (5.4, 7.8), (4.8, 3.6), (5.2, 6.4)):
        a.annotate("", (x1, 2.4), (x0, 1.35), arrowprops={"arrowstyle": "->", "color": dk.HEAT, "connectionstyle": "arc3,rad=0.25"})
    for x in (1.8, 3.0, 4.2, 5.4, 6.6, 7.8):
        dk.arrow(a, x, 2.4, x, 4.2, color=dk.BLUE, width=1.0)
    a.text(5, 5.0, "film to the air over the whole top (the catalogue theta_SA)", ha="center", fontsize=8)
    a.text(5, 7.2, "spreading in the base under a small source", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 6.3, "extra resistance = R(plate) - R(catalogue test source)", ha="center", fontsize=8)
    a = axs[1]
    names = ["Al 1 mm", "Al 3 mm", "Cu 3 mm", "steel 1 mm", "steel 3 mm"]
    s33 = [3.7, 1.9, 1.0, 13.9, 7.0]                       # research/component-heatsink/README.md 4.7 (half cell to the source face added)
    s5 = [3.3, 1.5, 0.8, 12.1, 5.5]
    x = np.arange(len(names))
    a.bar(x - 0.2, s33, 0.4, color="#1f77b4", label="3.3 mm source (chain 46.6 K/W)")
    a.bar(x + 0.2, s5, 0.4, color="#ff7f0e", label="5 mm source (chain 41 K/W)")
    a.set_xticks(x); a.set_xticklabels(names); a.set_ylabel("share of the top chain (%)")
    a.set_title("base spreading as a share of the whole top chain (component-heatsink README 4.7)", fontsize=9)
    a.legend(fontsize=8); a.grid(alpha=0.3, axis="y")
    dk.save(fig, path, "Heatsink on a component: plate or only K/W? (research notes R8)")


def continuum(path):
    """!
    @brief Draw the continuum problem of theory section 1.1: the conduction equation in the board and in a block, the exchange with the air on every face, the edges, and the heater as a uniform power over a footprint.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(14, 5.2, 1, 2)
    a = axs[0]; a.set_xlim(0, 12); a.set_ylim(0, 9)
    a.add_patch(Polygon([[1.5, 2.0], [8.5, 2.0], [10.5, 3.6], [3.5, 3.6]], fc=dk.FR4, ec="k"))
    a.add_patch(Polygon([[1.5, 2.0], [3.5, 3.6], [3.5, 2.9], [1.5, 1.3]], fc="#c8dcb9", ec="k"))
    a.add_patch(Polygon([[1.5, 1.3], [8.5, 1.3], [8.5, 2.0], [1.5, 2.0]], fc="#b4cca3", ec="k"))
    a.add_patch(Polygon([[4.4, 2.5], [5.8, 2.5], [6.2, 2.85], [4.8, 2.85]], fc="#f4b6b6", ec="k"))
    a.text(5.3, 2.67, "q", ha="center", va="center", fontsize=8)
    for x, y in ((3.3, 3.0), (6.8, 3.2), (8.4, 2.6)):
        dk.arrow(a, x, y + 0.2, x, y + 1.8, color=dk.HEAT)
    a.text(8.2, 5.4, "-k dT/dn = h (T - T_amb)\nh = h_conv + h_rad", fontsize=8.5)
    dk.arrow(a, 9.6, 1.6, 11.3, 1.6, color=dk.HEAT); a.text(10.4, 1.9, "h_side", fontsize=8, ha="center")
    a.text(6, 8.2, "the board (and any block) as a solid", ha="center", fontsize=9, fontweight="bold")
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 9)
    a.text(5, 8.2, "what the equations say", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 6.4, "rho c dT/dt = div(k grad T) + q", ha="center", fontsize=12)
    a.text(5, 4.9, "k is a tensor: (k_ip, k_ip, k_th) for FR-4, k_cu for copper, k for a metal block", ha="center", fontsize=8.5)
    a.text(5, 3.8, "faces: exchange with the air by convection and radiation, h in W/m2K", ha="center", fontsize=8.5)
    a.text(5, 2.7, "edges: h_side, or insulated", ha="center", fontsize=8.5)
    a.text(5, 1.6, "sources: the power P of a heater spread uniformly over a footprint (a polygon on one layer)", ha="center", fontsize=8.5)
    a.text(5, 0.5, "steady state: dT/dt = 0", ha="center", fontsize=8.5, style="italic")
    dk.save(fig, path, "The continuum problem (theory section 1.1)")


def coverage(path):
    """!
    @brief Draw how a footprint polygon becomes the source vector of a heater: each cell is sampled on an s x s lattice, the coverage is the fraction of samples inside the polygon (even-odd test), and the power is shared in proportion, so it is exact for any grid (theory section 1.3). The coverages are computed here for a triangle.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    from matplotlib.path import Path as MPath
    fig, axs = plt.subplots(1, 2, figsize=(14, 5.2), gridspec_kw={"width_ratios": [1.3, 1]})
    tri = np.array([[1.3, 1.2], [5.6, 2.1], [2.7, 5.4]])
    poly = MPath(tri)
    n = 7
    s = 8
    cov = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            xs = i + (np.arange(s) + 0.5) / s
            ys = j + (np.arange(s) + 0.5) / s
            X, Y = np.meshgrid(xs, ys)
            cov[j, i] = poly.contains_points(np.c_[X.ravel(), Y.ravel()]).mean()
    a = axs[0]
    a.imshow(cov, origin="lower", extent=(0, n, 0, n), cmap="Reds", vmin=0, vmax=1.2)
    for i in range(n + 1):
        a.axhline(i, color="grey", lw=0.5); a.axvline(i, color="grey", lw=0.5)
    a.add_patch(Polygon(tri, fill=False, ec="k", lw=2))
    xs = 3 + (np.arange(s) + 0.5) / s
    ys = 2 + (np.arange(s) + 0.5) / s
    X, Y = np.meshgrid(xs, ys)
    inside = poly.contains_points(np.c_[X.ravel(), Y.ravel()])
    a.scatter(X.ravel()[inside], Y.ravel()[inside], s=5, c="k"); a.scatter(X.ravel()[~inside], Y.ravel()[~inside], s=5, c="w", edgecolors="k", linewidths=0.4)
    for i in range(n):
        for j in range(n):
            if cov[j, i] > 0:
                a.text(i + 0.5, j + 0.5, f"{cov[j, i]:.2f}", ha="center", va="center", fontsize=7, color="k" if cov[j, i] < 0.7 else "w")
    a.set_xlim(0, n); a.set_ylim(0, n); a.set_aspect("equal"); a.set_xticks([]); a.set_yticks([])
    a.set_title("coverage of each cell: fraction of the 8 x 8 samples inside the footprint\n(the dotted cell shows its 64 samples: black inside, white outside)", fontsize=9)
    a = axs[1]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 9)
    a.text(5, 8.3, "from coverage to source", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 6.6, "Q_i = P c_i / sum(c)", ha="center", fontsize=13)
    a.text(5, 5.0, "the weights sum to 1: the power is exact\nwhatever the grid", ha="center", fontsize=9)
    a.text(5, 3.4, f"here: sum of the coverages = {cov.sum():.2f} cells,\nthe triangle has area {0.5 * abs((tri[1, 0] - tri[0, 0]) * (tri[2, 1] - tri[0, 1]) - (tri[1, 1] - tri[0, 1]) * (tri[2, 0] - tri[0, 0])):.2f} cells", ha="center", fontsize=9)
    a.text(5, 1.6, "a footprint smaller than a sample sends all the power\nto the cell of its centroid\ncopper fill: largest zone fill at every sample, mean over the cell", ha="center", fontsize=8.5)
    dk.save(fig, path, "Sources and geometry: sub-sampled coverage and an exact power (theory section 1.3)")


def ladder(path):
    """!
    @brief Draw the verification ladder of theory section 11: the checks from exact solutions up to the comparison between models, with the results of docs/theory.md, and the rung that is still missing (a physical board).
    @param path Output file.
    @return None.
    """
    fig, ax = dk.canvas(14, 6.4)
    ax.set_xlim(0, 14); ax.set_ylim(0, 8.2)
    rungs = [
        ("exact answers", "energy balance 1e-13 to 1e-9 on the test boards; the RC solution of a uniform board (Euler 1st order, Crank-Nicolson 2nd); closed form of the power loop 0.05 K; 1D series circuit 1e-6 K", "#d9efd0"),
        ("solvers against each other", "direct, CG and SOR agree to 4e-9 K on five boards", "#d9efd0"),
        ("published solutions", "Yovanovich's table within 0.7 to 0.8 % (2 % at epsilon 0.1); plate model +0.6 / -0.8 / -4.7 % (Seri Lee; the corner is the article's 5 % correlation);\nconvection formulas 0.05 and 0.3 % on printed worked examples (the accuracy of h itself is not measured)", "#cfe3f5"),
        ("independent 3D solutions", "3D solid and finite-element solids: FVM 0.1 to 0.5 % on four boards; 3D solid 0.3 % on three boards, +4.9 % on a heater-sized one-sided pad at 1 mm;\nan independent solver in the tests: coupon within 0.2 % (FVM, 3D solid, Analytic), 0.3 % (Lumped), 1.2 % (FDM)", "#cfe3f5"),
        ("models against each other", "19 scenarios, four models and the 3D solid (the Lumped and Analytic models fail in known cases and the input checks warn)", "#f3d9b1"),
        ("a physical board", "NOT DONE: no model has been compared with measurements; calibrate_convection fits one measurement", "#f4b6b6"),
    ]
    for k, (t, d, c) in enumerate(rungs):
        y = 6.9 - 1.2 * k
        dk.box(ax, 0.3 + 0.35 * k, y, 3.2, 0.9, t, c, size=8, bold=(k == 5))
        ax.text(4.0 + 0.35 * k, y + 0.45, d, va="center", fontsize=7.8)
    dk.arrow(ax, 0.1, 0.4, 0.1, 7.8, color="grey")
    ax.text(0.0, 8.0, "more independent, more convincing", fontsize=8, color="grey")
    dk.save(fig, path, "The verification ladder (theory section 11)")


def orientation(path):
    """!
    @brief Draw the board orientations the program knows (horizontal with layer 1 up, vertical) and plot the Nusselt number against the Rayleigh number of the three natural-convection laws (hot face up, hot face down, vertical plate), the laws of theory section 8 with air properties held constant (illustrative).
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(14, 5.0), gridspec_kw={"width_ratios": [1.1, 1]})
    a = axs[0]; a.axis("off"); a.set_xlim(0, 12); a.set_ylim(0, 9)
    for x0, lab in ((0.5, "hot face up"), (4.3, "hot face down")):
        dk.layer(a, x0, 3.0, 3.0, 0.3, dk.FR4, size=7)
        a.text(x0 + 1.5, 2.4, lab, ha="center", fontsize=8)
    for x in (1.0, 2.0, 3.0):
        dk.arrow(a, x, 3.4, x, 5.0, color=dk.HEAT, width=1.2)
    for x in (4.8, 5.8, 6.8):
        dk.arrow(a, x, 2.9, x, 1.5, color=dk.HEAT, width=0.8)
    a.text(2.0, 5.4, "layer 1 looks up:\nthe upper face loses more", ha="center", fontsize=7.5)
    a.text(5.8, 1.0, "the last layer looks down", ha="center", fontsize=7.5)
    dk.layer(a, 9.2, 1.2, 0.3, 4.2, dk.FR4)
    for y in (2.0, 3.2, 4.4):
        dk.arrow(a, 9.6, y, 9.6, y + 1.0, color=dk.HEAT, width=1.0); dk.arrow(a, 9.1, y, 9.1, y + 1.0, color=dk.HEAT, width=1.0)
    a.text(9.4, 0.5, "vertical:\nboth faces alike", ha="center", fontsize=7.5)
    a.text(6, 8.3, "the two orientations of the Board panel", ha="center", fontsize=9, fontweight="bold")
    a.text(6, 7.0, "typed coefficients ignore the orientation; tilted boards are not considered;\na colder-than-air face swaps up and down", ha="center", fontsize=8)
    a = axs[1]
    Ra = np.logspace(3, 10, 200)
    Pr = 0.71
    # Face turned up: 0.54 Ra^(1/4) to 1e7, then Lienhard 2024 eq. 8.35 (the law of convection.py since fix/horizontal-face-laws)
    up = np.where(Ra <= 1e7, 0.54 * Ra ** 0.25, 0.14 * Ra ** (1 / 3) * (1 + 0.0107 * Pr) / (1 + 0.01 * Pr))
    down = 0.475 * Ra ** 0.2                                                  # Face turned down: the 1/5 law of convection.py (Goldstein-Lau average)
    vert = (0.825 + 0.387 * Ra ** (1 / 6) / (1 + (0.492 / Pr) ** (9 / 16)) ** (8 / 27)) ** 2
    a.loglog(Ra, up, color=dk.HEAT, label="horizontal, hot face up, 0.54 Ra^(1/4); Lienhard eq. 8.35 above Ra 1e7")
    a.loglog(Ra, down, color=dk.BLUE, label="horizontal, hot face down, 0.475 Ra^(1/5) (0.62 of face up at Ra 1e3, 0.49 at 1e5)")
    a.loglog(Ra, vert, color="#2ca02c", label="vertical plate (Churchill and Chu, general form; laminar form optional), Pr = 0.71")
    a.set_xlabel("Rayleigh number"); a.set_ylabel("Nusselt number")
    a.set_title("the laws of the program (theory section 8)", fontsize=9)
    a.legend(fontsize=7.5); a.grid(alpha=0.3, which="both")
    dk.save(fig, path, "Board orientation, kept simple (models section 18)")


def architecture(path):
    """!
    @brief Draw how the program is organised for a user of the API and the command line: the problem builder, the options, simulate (input checks, the models with the pieces they share, profiles and time, the warnings after the run), the results and what is saved, with the application, its calculation process and the command line (models section 7).
    @details Updated for the laminate nodes of one-layer boards (`laminate.py`), the thick-plate warning (`checks.check_thick_plates`), the natural convection form option (`Board.natural_form`), the inner copper option of the templates (`Board.template_inner_oz`), the outline cover and edge assignment (`geometry.edge_length_on_board`), the 3D solid size limit (`solid3d.MAX_CELLS`, 250 000 unknowns) and the power calculator (`inverse.py`).
    @param path Output file.
    @return None.
    """
    fig, ax = dk.canvas(15, 7.2)
    ax.set_xlim(0, 15); ax.set_ylim(0, 9.4)
    dk.box(ax, 0.2, 7.2, 3.4, 1.8, "Problem\n(board: stack-up, outline,\nnatural_form, template_inner_oz;\nzones, parts, vias, heatsinks)", "#cfe3f5", size=7.5)
    dk.box(ax, 0.2, 4.9, 3.4, 1.6, "SolverOptions\n(models, cell size, solver,\ncomputed h, profiles)", "#cfe3f5", size=7.5)
    dk.box(ax, 4.4, 5.0, 3.0, 3.6, "simulate()\n\n1 input checks (checks.py)\n2 run the models\n3 profile decision and\n   time simulation\n4 warnings after the run:\n   parts, thick plates", "#f3d9b1", size=7.5, bold=True)
    for k, (t, c) in enumerate((("FVM (reference)", "#d9efd0"), ("FDM", "#e8e8e8"), ("Lumped (LPTN)", "#e8e8e8"), ("Analytic", "#e8e8e8"), ("3D solid (steady; refused above\n250 000 unknowns, the others still run)", "#e8e8e8"))):
        dk.box(ax, 8.2, 8.0 - 1.05 * k, 3.1, 0.85, t, c, size=7)
    dk.box(ax, 12.2, 6.0, 2.6, 2.4, "Simulation\n\ntable, error against\nthe FVM, energy\nbalance, warnings", "#f4b6b6", size=7.5)
    dk.box(ax, 12.2, 3.3, 2.6, 1.6, "save()\nreport, JSON, CSV\nfields, figures", "#e8e8e8", size=7.5)
    for (x0, y0, x1, y1) in ((3.6, 8.1, 4.4, 7.4), (3.6, 5.7, 4.4, 6.2), (7.4, 7.0, 8.2, 7.6), (11.3, 7.3, 12.2, 7.2), (13.5, 6.0, 13.5, 4.9)):
        dk.arrow(ax, x0, y0, x1, y1)
    dk.box(ax, 0.2, 0.3, 3.6, 1.35, "command line: python -m pcbthermal\nrun, transient, solvers, calibrate,\nconvergence, convert, example, gui", "#d9d9d9", size=7)
    dk.box(ax, 4.2, 0.3, 3.6, 1.35, "application (PySide 6)\nruns a job in a separate process\n(jobs.py; cancel = terminate)", "#d9d9d9", size=7)
    dk.box(ax, 8.2, 0.3, 3.2, 1.35, "inverse.py: the power calculator\n(the board model run backwards,\nband with design terms)", "#d9d9d9", size=7)
    # The pieces that several models share
    dk.box(ax, 4.2, 1.95, 7.2, 1.55, "shared by the models: laminate.py (laminate nodes of a one-layer board), blocks.py (metal blocks),\nconvection.py (computed h, natural_form general or laminar), geometry.py (outline cover and edge\nassignment, edge_length_on_board), model.stackup_template (0.5 oz or 1 oz inner copper)", "#fbf1d6", size=7)
    ax.text(12.2, 2.3, "the sparse solvers must not run in\ntwo threads at once: the application\nserialises its calculations (one lock)", fontsize=7, va="center")
    for x in (2.0, 6.0):
        dk.arrow(ax, x, 1.65, 4.9 if x > 3 else 2.6, 4.9, color="grey")
    dk.save(fig, path, "Python API and command line: the flow from a problem to a report (models section 7)")


def legacy(path):
    """!
    @brief Plot the error on the temperature rise of the removed wxPython program and of the current models on the same example board (the table of docs/validation.md section 6), on a symmetric logarithmic axis.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    rows = [("old Analytic basic", 851), ("old Lumped basic", -88), ("old Analytic advanced", 55845), ("old Lumped advanced", 597),
            ("old FDM 10 mm", 64), ("old FDM 2 mm", -15), ("old FDM 1 mm", -32), ("old FDM 1 mm tight", -5.5),
            ("FVM 1 mm", 0.0), ("FDM 1 mm", -2.4), ("Lumped", -1.9), ("Analytic", -1.9)]
    fig, axs = plt.subplots(1, 2, figsize=(14, 5.4), gridspec_kw={"width_ratios": [1.5, 1]})
    a = axs[0]
    names = [r[0] for r in rows]; vals = [r[1] for r in rows]
    cols = ["#d62728"] * 8 + ["#2ca02c"] * 4
    a.barh(range(len(rows)), vals, color=cols)
    a.set_xscale("symlog", linthresh=1.0); a.set_yticks(range(len(rows))); a.set_yticklabels(names, fontsize=8); a.invert_yaxis()
    a.axvline(0, color="k", lw=0.8)
    a.set_xlabel("error on the temperature rise (%, symmetric log axis)")
    a.set_title("same example board (reference 85.81 C): the removed program (red) and the current models (green)", fontsize=9)
    a.grid(alpha=0.3, axis="x", which="both")
    a = axs[1]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 9)
    a.text(5, 8.4, "what went wrong in the old FDM", ha="center", fontsize=9, fontweight="bold")
    items = ["a stopping rule on the step size (false convergence):\n  the error grows when the mesh is refined (1 mm: -32 %)",
             "a heater power that depended on the grid\n  (10 mm mesh: 8.17 W injected for 5.50 W)",
             "no lateral conduction in FR-4; solid vias;\n  heatsinks on inner layers ignored",
             "boundary nodes with a full cell",
             "not the finite-difference idea: a correct FDM\n  lands within 2.4 % of the FVM at 1 mm\n  (1.1 % at 0.5 mm, 0.1 % without vias)"]
    for k, t in enumerate(items):
        a.text(0.3, 7.2 - 1.4 * k, "- " + t, fontsize=8, va="center")
    dk.save(fig, path, "The removed wxPython program against the current one (validation section 6)")


def time_results(path):
    """!
    @brief Plot the time-dependent checks of docs/validation.md section 7: the maximum error of implicit Euler and Crank-Nicolson against the step (first and second order) and the hottest point after a power step in the FVM against the FDM and the Analytic model, with the values of that section.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.8))
    a = axs[0]
    dts = np.array([1, 2, 4, 8.0])
    eul = np.array([3.06, 1.67, 0.87, 0.45]); cn = np.array([0.315, 0.077, 0.019, 0.005])
    a.loglog(dts, eul, "o-", color=dk.BLUE, label="implicit Euler")
    a.loglog(dts, cn, "s-", color=dk.HEAT, label="Crank-Nicolson")
    a.loglog(dts, eul[0] / dts, "--", color="grey", label="order 1"); a.loglog(dts, cn[0] / dts ** 2, ":", color="grey", label="order 2")
    a.set_xlabel("steps per original step (dt, dt/2, dt/4, dt/8)"); a.set_ylabel("maximum error over three time constants (K)")
    a.set_title("exact RC check (time constant 109.1 s, steady rise 40 K)", fontsize=9); a.legend(fontsize=7.5); a.grid(alpha=0.3, which="both")
    a = axs[1]
    t1 = np.array([0, 0.12, 0.82, 3.6, 15, 60, 120.0])
    fvm = [25.0, 30.4, 43.6, 53.3, 61.3, 70.7, 76.6]; fdm = [25.0, 30.3, 43.1, 52.7, 60.6, 70.0, 75.9]
    a.semilogx(np.maximum(t1, 0.05), fvm, "o-", color=dk.BLUE, label="FVM"); a.semilogx(np.maximum(t1, 0.05), fdm, "s--", color=dk.HEAT, label="FDM")
    a.set_xlabel("time (s)"); a.set_ylabel("hottest point (C)"); a.set_title("step animation, example board at 2 mm:\nFDM within 0.7 C of the FVM", fontsize=9)
    a.legend(fontsize=8); a.grid(alpha=0.3, which="both")
    a = axs[2]
    t2 = np.array([0, 0.12, 0.35, 0.82, 1.8, 3.6, 7.4, 15, 30, 60, 120.0])
    fv = [25.0, 30.5, 37.4, 44.0, 49.3, 53.7, 57.7, 61.7, 66.1, 71.2, 77.1]; an = [25.0, 30.6, 37.4, 43.4, 48.0, 52.0, 55.8, 59.8, 64.1, 69.4, 76.0]
    a.semilogx(np.maximum(t2, 0.05), fv, "o-", color=dk.BLUE, label="FVM"); a.semilogx(np.maximum(t2, 0.05), an, "^--", color="#2ca02c", label="Analytic (vias calibrated per heater)")
    a.set_xlabel("time (s)"); a.set_ylabel("hottest point (C)"); a.set_title("step animation, 4 W + 1.5 W at 1 mm:\nAnalytic within 2.2 C at every time", fontsize=9)
    a.legend(fontsize=8); a.grid(alpha=0.3, which="both")
    dk.save(fig, path, "Time-dependent results (validation section 7)")


def input_checks(path):
    """!
    @brief Draw the situations that the input checks warn about on one board: a heater partly outside, a heater with no copper under it, a copper edge across a footprint, a heater only a few cells wide, overlapping heaters, a via outside the board, a metal block with no copper under it (models section 3).
    @param path Output file.
    @return None.
    """
    fig, ax = dk.canvas(16, 6.2)
    ax.set_xlim(0, 17); ax.set_ylim(0, 8)
    ax.add_patch(Rectangle((0.5, 1.0), 9.0, 6.0, fc=dk.FR4, ec="k", lw=1.5))
    ax.add_patch(Rectangle((0.5, 1.0), 4.4, 3.2, fc=CU, ec="none", alpha=0.7))
    items = [
        (Rectangle((9.0, 5.6), 1.4, 1.0, fc="#f4b6b6", ec="k"), (9.7, 6.1), "1"),
        (Rectangle((1.0, 4.6), 1.2, 1.0, fc="#f4b6b6", ec="k"), (1.6, 5.1), "2"),
        (Rectangle((4.3, 2.2), 1.2, 1.0, fc="#f4b6b6", ec="k"), (4.9, 2.7), "3"),
        (Rectangle((6.6, 1.3), 0.22, 1.4, fc="#f4b6b6", ec="k"), (6.7, 2.0), "4"),
        (Rectangle((2.2, 1.4), 1.0, 0.8, fc="#f4b6b6", ec="k"), (2.7, 1.8), "5"),
        (Rectangle((2.7, 1.6), 1.0, 0.8, fc="#e8b6b6", ec="k"), (3.2, 2.0), ""),
    ]
    for patch, (x, y), n in items:
        ax.add_patch(patch)
    ax.text(9.7, 6.1, "1", ha="center", va="center", fontsize=9, fontweight="bold")
    ax.text(1.6, 5.1, "2", ha="center", va="center", fontsize=9, fontweight="bold")
    ax.text(4.9, 2.7, "3", ha="center", va="center", fontsize=9, fontweight="bold")
    ax.text(7.35, 2.0, "4", ha="left", va="center", fontsize=9, fontweight="bold")
    ax.text(2.2, 2.45, "5", ha="center", va="bottom", fontsize=9, fontweight="bold")
    ax.add_patch(Circle((9.9, 2.5), 0.12, fc="k")); ax.text(10.15, 2.5, "6", va="center", fontsize=9, fontweight="bold")
    ax.add_patch(Rectangle((6.0, 4.8), 2.0, 1.4, fc=dk.METAL, ec="k", alpha=0.8)); ax.text(7.0, 5.5, "7", ha="center", va="center", fontsize=9, fontweight="bold")
    txt = ["1  heater partly outside the board: its power is moved onto the part inside",
           "2  no copper under a heater",
           "3  a copper edge or hatching crosses a footprint: Lumped and Analytic unreliable",
           "4  a heater only a few cells wide (the cell is larger than the part)",
           "5  overlapping heaters",
           "6  a via (or a zone) outside the board",
           "7  a metal block with no copper under it, or an almost perfect contact",
           "8  fins closer than the air gap that still air allows (metal block)",
           "9  after the run: a thick, poorly conducting plate or block under a part\n    (the surface can be hotter than the node: check_thick_plates)",
           "   and: a footprint of zero area, a zone or a block partly outside the board,\n   overlapping heatsinks, zero total power; a 3D solid above 250 000 unknowns is not run"]
    for k, t in enumerate(txt):
        ax.text(10.7 if False else 9.9 + 0.0, 7.4 - 0.0, "", fontsize=1)
    for k, t in enumerate(txt):
        ax.text(0.5, 0.55 - 0.0 * k, "", fontsize=1)
    ax.text(10.9, 7.3, "what the checks warn about", fontsize=9, fontweight="bold", va="top")
    for k, t in enumerate(txt):
        ax.text(10.9, 6.7 - 0.62 * k, t, fontsize=7.2, va="top")
    ax.text(0.5, 0.3, "check_problem never blocks a run: each warning says what is wrong and what to do; they are also shown live under the Run button", fontsize=8, style="italic")
    dk.save(fig, path, "The input checks: what makes a result doubtful (models section 3)")


def curved_boards(path):
    """!
    @brief Draw a rounded corner as a polygon with 4, 8, 16 and 32 edges and plot the area lost against the number of edges, computed from the closed form of an inscribed polygon and compared with the values of docs/models.md section 14.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(14, 5.0), gridspec_kw={"width_ratios": [1.2, 1]})
    a = axs[0]; a.set_aspect("equal"); a.axis("off")
    r = 1.0
    for k, n in enumerate((4, 8, 16, 32)):
        ox = k * 2.6
        th = np.linspace(0, np.pi / 2, 200)
        a.plot(ox + r - r * np.cos(th), r - r * np.sin(th) * 0 + 0 * th + (r * np.sin(th)) - r + 0, color="#bbbbbb", lw=0)   # placeholder keeps the axes
        # corner at the origin of the local frame: arc centre (r, r), arc from (0, r) to (r, 0)
        ang = np.linspace(np.pi, 1.5 * np.pi, n + 1)
        px = ox + r + r * np.cos(ang); py = r + r * np.sin(ang)
        a.fill([ox + 0, *px, ox + 0], [0, *py, 0], color="#f3d9b1", ec="none")
        a.plot(ox + r + r * np.cos(np.linspace(np.pi, 1.5 * np.pi, 100)), r + r * np.sin(np.linspace(np.pi, 1.5 * np.pi, 100)), "k--", lw=0.8)
        a.plot(px, py, "o-", color=dk.HEAT, ms=3, lw=1.2)
        a.text(ox + 0.9, -0.35, f"{n} edges", ha="center", fontsize=8)
    a.set_title("the polygon lies inside the true arc and loses a sliver of area", fontsize=9)
    a = axs[1]
    n = np.array([4, 8, 16, 32])
    piece = (1 - (2 * n / np.pi) * np.sin(np.pi / (2 * n))) * (np.pi / 4) / (1 - np.pi / 4) * 100
    board = piece / 100 * 4 * (1 - np.pi / 4) * 144 / (2400 - 4 * (1 - np.pi / 4) * 144) * 100
    a.loglog(n, piece, "o-", color=dk.HEAT, label="corner piece (computed)")
    a.loglog(n, board, "s-", color=dk.BLUE, label="whole 60 x 40 mm board, 12 mm corners (computed)")
    for x, y in zip(n, [9.3, 2.4, 0.6, 0.15]): a.plot(x, y, "k^", ms=7)
    for x, y in zip(n, [0.51, 0.13, 0.03, 0.008]): a.plot(x, y, "kv", ms=7)
    a.plot([], [], "k^", label="values in docs/models.md 14 (piece)"); a.plot([], [], "kv", label="values in docs/models.md 14 (board)")
    a.set_xlabel("edges per corner"); a.set_ylabel("area error (%)")
    a.set_title("the closed form reproduces the values of the documentation", fontsize=9)
    a.legend(fontsize=7.5); a.grid(alpha=0.3, which="both")
    dk.save(fig, path, "Curved boards are polygons: edges against area error (models section 14)")


def prepreg(path):
    """!
    @brief Draw several sheets in one dielectric gap (a prepreg and a core) combined as resistances in series through the thickness and conductances in parallel in the plane, and plot the sensitivity of the rise to the stack-up numbers with the values of docs/models.md section 17.
    @param path Output file.
    @return None.
    """
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(14, 5.0), gridspec_kw={"width_ratios": [1, 1.1]})
    a = axs[0]; a.axis("off"); a.set_xlim(0, 10); a.set_ylim(0, 9)
    dk.layer(a, 1.0, 6.2, 5.0, 0.35, CU, "copper", size=7)
    dk.layer(a, 1.0, 5.6, 5.0, 0.6, "#b8d8a6", "prepreg: t1, k1", size=7)
    dk.layer(a, 1.0, 3.2, 5.0, 2.4, dk.FR4, "core: t2, k2", size=7)
    dk.layer(a, 1.0, 2.85, 5.0, 0.35, CU, "copper", size=7)
    a.annotate("", (6.4, 6.55), (6.4, 2.85), arrowprops={"arrowstyle": "<->"}); a.text(6.6, 4.7, "gap = t1 + t2", fontsize=8)
    a.text(1.0, 8.2, "several sheets in one gap, one effective sheet:", fontsize=9, fontweight="bold")
    a.text(1.0, 7.5, "through:  k = sum(t) / sum(t / k)      (series)", fontsize=8.5)
    a.text(1.0, 1.9, "in plane:  k = sum(t k) / sum(t)      (parallel)", fontsize=8.5)
    a.text(1.0, 1.2, "density by thickness, specific heat by mass", fontsize=8.5)
    a.text(1.0, 0.4, "the pressed thickness counts, not the nominal one before lamination", fontsize=8, style="italic")
    a = axs[1]
    names = ["copper thickness +-15 %", "dielectric k +-30 % (with vias)", "dielectric k +-30 % (no vias)", "dielectric thickness +-10 %", "prepreg 0.25 against cores 0.35"]
    lo = [-5.0, -0.8, -2.3, -0.4, -0.1]; hi = [5.0, 1.0, 3.3, 0.4, 0.1]
    y = np.arange(len(names))
    a.barh(y, hi, color="#d62728", label="up"); a.barh(y, lo, color="#1f77b4", label="down")
    a.set_yticks(y); a.set_yticklabels(names, fontsize=8); a.invert_yaxis(); a.axvline(0, color="k", lw=0.8)
    a.set_xlabel("change of the temperature rise (%) for the plus and minus change of the number")
    a.set_title("how much each stack-up number matters (typical 4 layers, 3 W, nine vias)", fontsize=9); a.grid(alpha=0.3, axis="x")
    dk.save(fig, path, "Prepreg and sheets in a gap (models section 17)")


def why_agree(path):
    """!
    @brief Draw why the FVM and the Analytic model give about the same numbers: they solve the same layered model (one exactly, one numerically), the real board differs from it by an error they share, and part of the agreement was tuned (validation section 4).
    @param path Output file.
    @return None.
    """
    fig, ax = dk.canvas(14, 5.6)
    ax.set_xlim(0, 14); ax.set_ylim(0, 8)
    dk.box(ax, 0.3, 3.2, 3.6, 1.8, "the layered model\n(sheets, vertical resistances,\none h per face)", "#cfe3f5", size=8.5, bold=True)
    dk.box(ax, 5.2, 5.6, 3.2, 1.5, "FVM: its numerical solution\n(mesh error under 0.3 % from 1 mm)", "#d9efd0", size=8)
    dk.box(ax, 5.2, 3.5, 3.2, 1.5, "Analytic: its exact solution on a uniform\nsheet with insulated edges; tuned to the FVM", "#d9efd0", size=8)
    dk.box(ax, 5.2, 1.0, 3.2, 1.6, "3D solid / finite elements:\nthe independent check\n(no tuning)", "#f3d9b1", size=8)
    dk.box(ax, 10.2, 3.2, 3.5, 1.8, "the real board", "#e8e8e8", size=9, bold=True)
    for (x0, y0, x1, y1) in ((3.9, 4.6, 5.2, 6.2), (3.9, 4.1, 5.2, 4.2), (10.2, 3.8, 8.4, 1.8)):
        dk.arrow(ax, x0, y0, x1, y1)
    ax.text(8.8, 7.3, "agree: two solutions of one model; on uniform boards the 0.3 to 1 %\nleft is the edge loss the Analytic leaves out, not the FVM mesh", fontsize=8, ha="left", va="top", color="#2a7d2a")
    ax.text(8.8, 6.2, "the model error (0.4 to 3 % against\nthe 3D solid) is shared by both", fontsize=8, ha="left", va="top")
    ax.text(0.3, 1.6, "they diverge where the geometry is not uniform\nnear a heater: pads, copper edges, corners", fontsize=8.5)
    ax.text(0.3, 0.5, "so 'FVM = more precise' does not hold in general:\nwhat the FVM has is freedom of geometry", fontsize=8.5, style="italic")
    dk.save(fig, path, "Why the FVM and the Analytic model agree (validation section 4)")


def document_map(path):
    """!
    @brief Draw the map of `docs/theory.md`: the board description, the layered idealisation, the five models and the pieces they share (sources, vias, metal blocks, heat transfer coefficients, parts, profiles).
    @param path Output file.
    @return None.
    """
    fig, ax = dk.canvas(15, 6.4)
    ax.set_xlim(0, 15); ax.set_ylim(0, 8.6)
    dk.box(ax, 0.3, 6.9, 14.4, 1.4, "the board of the Problem: layers and stack-up, zones (copper fill), heaters and parts, vias, heatsinks and blocks, h per face, outline\n(section 1.1: the continuum problem; section 0: the symbols)", "#e8e8e8", size=8.5, bold=True)
    dk.box(ax, 0.3, 4.9, 8.1, 1.4, "1.2 the layered idealisation: one node per copper layer and plan position,\nthe gap a 1D resistance, one h per face (1.3 sources, 1.4 a one-layer board)", "#cfe3f5", size=8)
    dk.box(ax, 9.6, 4.9, 3.0, 1.4, "4. 3D solid\nreal slabs, no idealisation", "#f3d9b1", size=8, bold=True)
    names = (("2. FVM\nthe reference", 0.3), ("3. FDM\ncomparison", 2.3), ("5. Lumped\nrings", 4.3), ("6. Analytic\ncosine series", 6.3))
    for txt, x in names:
        dk.box(ax, x, 3.0, 1.8, 1.2, txt, "#d9efd0", size=8, bold=True)
        dk.arrow(ax, x + 0.9, 4.9, x + 0.9, 4.2)
    dk.arrow(ax, 4.0, 6.9, 4.0, 6.3); dk.arrow(ax, 11.1, 6.9, 11.1, 6.3)
    ax.text(11.1, 4.6, "same grid and sources as the FVM", fontsize=7.5, ha="center", va="top")
    ax.text(9.6, 3.6, "a layered model against\nthe 3D solid: the error of the\nidealisation (section 11)", fontsize=7.5, va="center")
    shared = (("7. metal blocks\n(plate, fins)", 0.3), ("1.5 vias\n(2.6 well, 5.1, 6.1 constriction)", 2.7), ("8. h per face\n(Picard loop)", 5.1), ("9. parts\n(junction, top path)", 7.5), ("10. profiles\n(time)", 9.9), ("11. verification\n(the ladder)", 12.3))
    ax.text(0.3, 2.3, "pieces that every model (or most) uses (yellow) or that run around the solvers (red)", fontsize=8.5, fontweight="bold")
    for txt, x in shared:
        dk.box(ax, x, 0.5, 2.2, 1.4, txt, "#f4b6b6" if "9." in txt or "8." in txt or "10." in txt else "#fff2b3", size=7.5)
    dk.save(fig, path, "Map of the theory: board, layered idealisation, five models and the shared pieces (theory header)")


def stackup_slabs(path):
    """!
    @brief Draw the advanced stack-up of theory section 1.2.1: a node per copper layer with the slab of half a gap on each side, gaps of different thickness, the vertical conductance of each gap and the sheets of one gap in series and side by side.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.4, 1, 3, ratios=[1.3, 1.0, 1.1])
    a = axs[0]; a.set_xlim(0, 12); a.set_ylim(0, 9)
    a.text(5, 8.6, "slab of a node: copper plus half of each adjacent gap", ha="center", fontsize=9, fontweight="bold")
    cu = 0.3
    y1, y2, y3 = 7.0, 4.3, 3.0                        # Top of copper 1, 2 and 3; the gaps are d1 = 2.4 and d2 = 1.0 (not to scale: illustrative)
    for y in (y1, y2, y3):
        dk.layer(a, 0.5, y - cu, 7.5, cu, CU)
    dk.layer(a, 0.5, y2, 7.5, y1 - cu - y2, dk.FR4); dk.layer(a, 0.5, y3, 7.5, y2 - cu - y3, "#b6d3a6")
    m1, m2 = y1 - cu - 0.5 * (y1 - cu - y2), y2 - cu - 0.5 * (y2 - cu - y3)     # Middle of the gap 1 and of the gap 2
    for yy in (m1, m2):
        a.plot([0.5, 9.4], [yy, yy], "k:", lw=0.9)
    for y in (y1, y2, y3):
        a.plot(4.2, y - cu / 2, "o", color="#1f4fd8", ms=6)
    a.text(8.3, y1 - 0.15, "node 1", fontsize=7.5, va="center"); a.text(8.3, y2 - 0.15, "node 2", fontsize=7.5, va="center"); a.text(8.3, y3 - 0.15, "node 3", fontsize=7.5, va="center")
    a.annotate("", (0.15, y1 - cu), (0.15, y2), arrowprops={"arrowstyle": "<->", "lw": 1})
    a.text(-0.1, (y1 + y2) / 2 - 0.15, "d1", fontsize=8, ha="right"); a.annotate("", (0.15, y2 - cu), (0.15, y3), arrowprops={"arrowstyle": "<->", "lw": 1})
    a.text(-0.1, (y2 + y3) / 2 - 0.15, "d2", fontsize=8, ha="right")
    for (top, bot, txt) in ((y1, m1, "slab 1 = t_cu + d1/2"), (m1, m2, "slab 2 = t_cu + d1/2 + d2/2"), (m2, y3 - cu, "slab 3 = t_cu + d2/2")):
        a.annotate("", (9.6, bot), (9.6, top), arrowprops={"arrowstyle": "<->", "lw": 1, "color": "#c23b3b"})
        a.text(9.8, (top + bot) / 2, txt, fontsize=7, va="center", color="#c23b3b")
    dk.arrow(a, 3, y1 + 0.1, 3, y1 + 0.9, color=dk.HEAT); a.text(3.3, y1 + 0.55, "h_top", fontsize=8, color=dk.HEAT)
    dk.arrow(a, 3, y3 - cu - 0.05, 3, y3 - cu - 0.85, color=dk.HEAT); a.text(3.3, y3 - cu - 0.5, "h_bottom", fontsize=8, color=dk.HEAT)
    a.text(5, 0.9, "the slabs add up to the thickness of the board;\nthe thicknesses here are illustrative", ha="center", fontsize=8, style="italic")
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 9)
    a.text(5, 8.6, "the network of the nodes", ha="center", fontsize=9, fontweight="bold")
    for k, y in enumerate((7.0, 4.2, 1.4)):
        dk.box(a, 2.8, y, 3.4, 1.0, f"node {k + 1}: S_{k + 1} (sheet),\nC_{k + 1} (capacity)", "#cfe3f5", size=7.5)
    for (ya, yb, j) in ((7.0, 5.2, 1), (4.2, 2.4, 2)):
        a.plot([4.5, 4.5], [ya, yb], "k", lw=1.2)
        a.add_patch(Rectangle((4.3, (ya + yb) / 2 - 0.3), 0.4, 0.6, fc="white", ec="k", lw=1.2))
        a.text(5.0, (ya + yb) / 2, f"g_{j} = k_th,{j} / d_{j}", fontsize=8, va="center")
    a.text(5, 0.4, "each gap j has its own d_j, k_th,j, k_ip,j, ρc_j", ha="center", fontsize=8)
    a = axs[2]; a.set_xlim(0, 11); a.set_ylim(0, 9)
    a.text(5.5, 8.6, "one gap made of several sheets", ha="center", fontsize=9, fontweight="bold")
    cols = ("#9bbf8a", "#d8e6a0", "#9bbf8a")
    for k, hh in enumerate((0.9, 0.5, 0.9)):
        dk.layer(a, 0.8, (6.0, 5.5, 4.6)[k], 4.0, hh, cols[k])
    for xx in (1.8, 2.8, 3.8):
        dk.arrow(a, xx, 7.4, xx, 3.9, color=dk.HEAT, width=1.0)
    a.text(2.8, 2.7, "through the gap: in series\nk_th = Σ t_i / Σ (t_i / k_th,i)", ha="center", fontsize=7.5)
    x0 = 6.4
    for k, w in enumerate((1.4, 0.8, 1.4)):
        dk.layer(a, x0, 4.4, w, 1.8, cols[k]); x0 += w
    dk.arrow(a, 6.2, 5.3, 10.3, 5.3, color=dk.HEAT, width=1.2); dk.arrow(a, 6.2, 4.7, 10.3, 4.7, color=dk.HEAT, width=1.0)
    a.text(8.3, 3.2, "along the gap: side by side\nk_ip = Σ t_i k_ip,i / Σ t_i", ha="center", fontsize=7.5)
    a.text(5.5, 0.9, "(combine_sheets; the sheets drawn are illustrative)", ha="center", fontsize=7.5, style="italic")
    dk.save(fig, path, "Advanced stack-up: the slab of a node, the gaps and the sheets of a gap (theory section 1.2.1)")


def block_section(path):
    """!
    @brief Draw the section of a metal block on the board with its heat paths (theory section 7): through the interface over copper, through the interface and half a slab of laminate over bare laminate, to the air by the exposed (finned) face and by the side walls, and the cell network those paths make.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.8, 1, 2, ratios=[1.45, 1.0])
    a = axs[0]; a.set_xlim(0, 12); a.set_ylim(0, 9)
    a.text(6, 8.6, "section: the paths of the heat (illustrative proportions)", ha="center", fontsize=9, fontweight="bold")
    dk.layer(a, 0.5, 1.6, 11, 1.6, dk.FR4)
    for (x0, x1) in ((0.5, 5.4), (7.4, 11.5)):
        dk.layer(a, x0, 3.0, x1 - x0, 0.25, CU)
    a.text(7.9, 2.35, "bare laminate\n(copper cut away)", fontsize=7, ha="center", va="center")
    dk.layer(a, 3.0, 3.25, 6.0, 0.25, "#f3d9b1")
    a.text(9.1, 3.375, "interface R''", fontsize=7, va="center")
    dk.layer(a, 3.0, 3.5, 6.0, 1.1, dk.METAL, "plate: k, t, covers a fraction c of each cell", size=7.5)
    for x in (3.3, 4.3, 5.3, 6.3, 7.3, 8.3):
        dk.layer(a, x, 4.6, 0.25, 1.9, dk.METAL)
    a.text(10.4, 7.2, "fins stand on the\nexposed face only", fontsize=7.5, ha="center")
    dk.arrow(a, 4.2, 3.0, 4.2, 3.75, color=dk.HEAT, width=1.4); a.text(0.8, 2.3, "over copper: through\nR'' only, weight f", fontsize=7, color=dk.HEAT, va="center")
    dk.arrow(a, 6.4, 1.9, 6.4, 3.75, color=dk.HEAT, width=1.4); a.text(6.6, 1.2, "over bare laminate: half a slab of FR-4 and R'',\nweight (1 - f)", fontsize=7, color=dk.HEAT)
    for x in (4.7, 6.0, 7.3):
        dk.arrow(a, x, 6.6, x, 7.6, color=dk.BLUE, width=1.2)
    a.text(6.0, 7.9, "exposed face: h_exp = h_face · fin_ratio + h_extra", ha="center", fontsize=7.5, color=dk.BLUE)
    dk.arrow(a, 3.0, 4.0, 2.0, 4.0, color=dk.BLUE, width=1.2); dk.arrow(a, 9.0, 4.0, 10.0, 4.0, color=dk.BLUE, width=1.2)
    a.text(9.3, 5.0, "side walls:\nh_wall = h_face + h_extra\n(no fin ratio)", fontsize=7, color=dk.BLUE)
    for x in (1.0, 11.0):
        dk.arrow(a, x, 3.3, x, 4.1, color=dk.BLUE, width=1.0)
    a.text(0.5, 5.0, "board face outside\nthe block: h_face", fontsize=7, color=dk.BLUE)
    a.text(6.0, 0.55, "the board face under the block loses nothing: its coefficient is multiplied by (1 - c)", fontsize=7.5, ha="center", style="italic")
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 9)
    a.text(5, 8.6, "one cell of the network", ha="center", fontsize=9, fontweight="bold")
    dk.box(a, 0.4, 1.0, 3.2, 1.4, "board node of the face\n(layer l)", "#9bbf8a", size=8)
    dk.box(a, 0.4, 4.6, 3.2, 1.4, "block node", dk.METAL, size=8)
    a.plot([2.0, 2.0], [2.4, 4.6], "k", lw=1.4)
    a.add_patch(Rectangle((1.8, 3.1), 0.4, 0.8, fc="white", ec="k", lw=1.2))
    a.text(2.4, 3.5, "G = c A [ f / R'' + (1 - f) / (R'' + r_half) ]", fontsize=7.5, va="center")
    a.text(2.0, 6.7, "neighbouring block nodes: S = k t c\n(harmonic mean, as the board)", ha="center", fontsize=7.5)
    dk.arrow(a, 3.6, 5.3, 6.4, 5.3, color=dk.BLUE); a.text(6.6, 5.3, "exposed: h_exp A c", fontsize=7.5, va="center", color=dk.BLUE)
    dk.arrow(a, 3.6, 4.9, 6.4, 4.2, color=dk.BLUE); a.text(6.6, 4.1, "sides: h_wall t L_edge", fontsize=7.5, va="center", color=dk.BLUE)
    a.text(5, 0.2, "r_half = half a layer slab over its k_th; c the cover of the cell by the block,\nf the copper fill of the board layer", ha="center", fontsize=7.5)
    dk.save(fig, path, "Metal block: the paths of the heat in section and the cell network they make (theory section 7)")


def laminate_nodes(path):
    """!
    @brief Draw the laminate nodes of theory section 1.4: a gap cut into n sub-gaps in the cells where copper is absent plus a margin, the single link elsewhere, the path across a copper edge, the one-layer board as a gap down to the bottom face.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(15, 5.6, 1, 3, ratios=[1.5, 1.0, 1.0])
    a = axs[0]; a.set_xlim(0, 14); a.set_ylim(0, 9)
    a.text(7, 8.6, "section across a copper edge (gap d = 1.6 mm, n = 4; illustrative)", ha="center", fontsize=9, fontweight="bold")
    # Two copper layers, the lower one with a window; the gap between them is cut in the masked cells
    dk.layer(a, 0.5, 6.0, 13, 0.3, CU); dk.layer(a, 0.5, 2.0, 5.5, 0.3, CU); dk.layer(a, 9.0, 2.0, 4.5, 0.3, CU)
    dk.layer(a, 0.5, 2.3, 13, 3.7, dk.FR4)
    ys = [6.0, 5.075, 4.15, 3.225, 2.3]
    for x0, x1 in ((6.0, 9.0),):
        for y in ys[1:-1]:
            a.plot([x0 - 2.0, x1 + 2.0], [y, y], "k:", lw=0.9)
    for y in ys[1:-1]:
        a.plot([4.0, 11.0], [y, y], "o", color="#1f4fd8", ms=0)
    for xx in (4.5, 6.0, 7.5, 9.0, 10.5):
        for y in ys[1:-1]:
            a.plot(xx, y, "o", color="#1f4fd8", ms=5)
    for xx in (4.5, 6.0, 7.5, 9.0, 10.5):
        a.plot(xx, 6.15, "o", color="#1f4fd8", ms=5)
    for xx in (1.5, 2.8, 12.0, 13.0):
        a.plot(xx, 6.15, "o", color="#1f4fd8", ms=5); a.plot(xx, 2.15, "o", color="#1f4fd8", ms=5)
        a.plot([xx, xx], [2.15, 6.15], color="#1f4fd8", lw=1.4)
    a.plot([4.5, 4.5], [2.15, 6.15], color="#1f4fd8", lw=0.8)
    a.add_patch(Rectangle((3.75, 1.5), 7.5, 5.2, fc="none", ec="#c23b3b", lw=1.2, ls="--"))
    a.text(7.5, 0.7, "cut cells: copper absent in one layer,\nplus the margin ceil(d/dx) + 1 cells", ha="center", fontsize=7.5, color="#c23b3b")
    a.text(1.8, 0.9, "single link\nk_z A / d", ha="center", fontsize=7.5)
    a.text(12.6, 0.9, "single link\nk_z A / d", ha="center", fontsize=7.5)
    dk.arrow(a, 6.0, 5.9, 7.2, 2.5, color=dk.HEAT, width=1.3)
    a.text(2.6, 4.6, "sideways across\nthe laminate\nunder the edge", fontsize=7.5, color=dk.HEAT, ha="center")
    a.text(7.5, 7.6, "copper nodes keep the copper and half of the first (last) sub-gap;\ninterior nodes hold (s_j + s_j+1)/2 of laminate; links k_z A / s_j", ha="center", fontsize=7.5)
    a = axs[1]; a.set_xlim(0, 10); a.set_ylim(0, 9)
    a.text(5, 8.6, "plan: which cells are cut", ha="center", fontsize=9, fontweight="bold")
    n = 9
    for i in range(n):
        for j in range(n):
            bare = (3 <= i <= 5) and (3 <= j <= 5)
            near = (2 <= i <= 6) and (2 <= j <= 6)
            col = "#ffd6d6" if bare else ("#fbe9c3" if near else "#e6eef7")
            a.add_patch(Rectangle((0.6 + i * 0.9, 0.9 + j * 0.75), 0.9, 0.75, fc=col, ec="#888888", lw=0.5))
    a.text(5, 0.35, "red: copper absent next to the gap (fill below 1)\norange: margin; blue: single link", ha="center", fontsize=7.5)
    a = axs[2]; a.set_xlim(0, 10); a.set_ylim(0, 9)
    a.text(5, 8.6, "n sub-gaps and a one-layer board", ha="center", fontsize=9, fontweight="bold")
    a.text(5, 7.2, "n = min(4, ceil(d / 0.4 mm))\nd = 0.4, 0.8, 1.6, 3.2 mm: n = 1, 2, 4, 4", ha="center", fontsize=8)
    dk.layer(a, 1.0, 4.9, 8, 0.3, CU, "copper (top face)", size=7)
    dk.layer(a, 1.0, 2.3, 8, 2.6, dk.FR4, "laminate: a gap down to the bottom face,\ncut like any gap where the copper is absent", size=7)
    dk.arrow(a, 5, 2.3, 5, 1.2, color=dk.HEAT); a.text(5.3, 1.5, "h_bottom on the last node", fontsize=7.5, color=dk.HEAT)
    dk.arrow(a, 5, 5.3, 5, 6.2, color=dk.HEAT); a.text(5.3, 5.8, "h_top", fontsize=7.5, color=dk.HEAT)
    a.text(5, 0.4, "Lumped: two laminate nodes; Analytic: a series film", ha="center", fontsize=7.5, style="italic")
    dk.save(fig, path, "The laminate nodes: the cut gap, the cells that are cut, the one-layer board (theory section 1.4)")


def problem_to_model(path):
    """!
    @brief Draw the problem the program solves and the way to a model: a section of a board with a part, copper planes, a via, the laminate and the air on both faces (heat paths in red), the shape of the temperature along the board (closed form of a 1D fin, illustrative), and the chain from the problem to the temperature map.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(19, 5.6, 1, 3, ratios=[1.35, 0.9, 1.0])
    a = axs[0]; a.set_xlim(0, 14); a.set_ylim(0, 10)
    a.text(7, 9.5, "a board in section: where the heat goes (illustrative proportions)", ha="center", fontsize=9, fontweight="bold")
    # Laminate with three copper planes (top, inner, bottom) and a via barrel through them
    dk.layer(a, 1.0, 3.0, 12, 3.0, dk.FR4)
    dk.layer(a, 1.0, 6.0, 12, 0.3, CU); dk.layer(a, 1.0, 4.5, 12, 0.2, CU); dk.layer(a, 1.0, 2.7, 12, 0.3, CU)
    dk.layer(a, 5.6, 2.7, 0.5, 3.6, CU)
    a.text(6.2, 3.4, "via", ha="left", fontsize=7.5)
    # The part: a package on the top copper with its power
    dk.layer(a, 3.4, 6.3, 3.0, 0.9, "#f4b6b6", "part: P (W)", size=8)
    dk.arrow(a, 4.9, 8.6, 4.9, 7.25, color="k"); a.text(5.2, 8.3, "power P", fontsize=7.5)
    # Heat paths: spread in the plane, down the via, convection and radiation to the air on both faces
    for x in (9.6, 11.0, 12.4):
        dk.arrow(a, x, 6.4, x, 7.8, color=dk.HEAT)
    a.text(11.0, 8.2, "convection + radiation\nfrom the top face", ha="center", fontsize=7.5, color=dk.HEAT)
    for x in (2.6, 4.5, 8.6, 11.0):
        dk.arrow(a, x, 2.6, x, 1.4, color=dk.HEAT)
    a.text(7.0, 0.7, "the same from the bottom face; the edges lose a little", ha="center", fontsize=7.5, color=dk.HEAT)
    # Sideways spreading drawn inside the top copper plane (it is the copper that carries it, not the air)
    dk.arrow(a, 6.5, 6.15, 8.3, 6.15, color=dk.HEAT, width=1.6); a.text(6.6, 6.55, "spreads sideways in the copper", fontsize=7.5, color=dk.HEAT)
    dk.arrow(a, 5.85, 6.0, 5.85, 3.0, color=dk.HEAT, width=1.3)
    a.text(6.2, 3.8, "down the via", ha="left", fontsize=7.5, color=dk.HEAT)
    a.text(1.2, 5.2, "laminate: hundreds of times\nless conductive than copper", fontsize=7.5)
    a.text(1.2, 6.6, "thin copper planes", fontsize=7.5, color=CU)
    # Middle: the shape of the rise along the top plane, closed form of an infinite 1D fin heated over |x| < a
    a = axs[1]
    x = np.linspace(-40.0, 40.0, 801)
    half = 3.0
    for lam, col, lab in ((5.0, dk.HEAT, "little copper: spreading length 5 mm"), (20.0, dk.BLUE, "planes of copper: spreading length 20 mm")):
        inside = 1.0 - np.exp(-half / lam) * np.cosh(x / lam)
        outside = np.sinh(half / lam) * np.exp(-np.abs(x) / lam)
        a.plot(x, np.where(np.abs(x) <= half, inside, outside), color=col, lw=2, label=lab)
    a.axvspan(-half, half, color="#f4b6b6", alpha=0.6, lw=0)
    a.text(0, 0.015, "part", ha="center", fontsize=8); a.set_ylim(0, 0.6)
    a.axis("on"); a.grid(alpha=0.3)
    a.set_xlabel("distance from the part (mm)"); a.set_ylabel("temperature rise / (q'' / h)")
    a.set_title("the rise along the board (1D fin, closed form, illustrative):\nsteep under the part, slow far away; more copper, lower peak", fontsize=8.5)
    a.legend(fontsize=7.5, loc="upper right")
    a = axs[2]; a.set_xlim(0, 10); a.set_ylim(0, 10)
    a.text(5, 9.5, "from the problem to a result", ha="center", fontsize=9, fontweight="bold")
    steps = (("the board: layers, copper, parts, vias,\nblocks, h per face (the Problem)", "#e8e8e8"),
             ("idealise: one node per copper layer, the gap a\nresistance (or real slabs for the 3D solid)", "#cfe3f5"),
             ("discretise: cells (FVM, FDM), rings (Lumped),\ncosine modes (Analytic)", "#daedd0"),
             ("solve the heat balance (matrix, network or series);\nh and the part split re-solved in loops around it", "#fdeeb4"),
             ("results: temperature map, hottest points,\njunctions, in steady state or in time", "#f4b6b6"))
    for i, (txt, col) in enumerate(steps):
        y = 7.6 - i * 1.8
        dk.box(a, 0.4, y, 9.2, 1.2, txt, color=col, size=8)
        if i < len(steps) - 1:
            dk.arrow(a, 5, y, 5, y - 0.6)
    dk.save(fig, path, "The problem and the way to a model")


def memory_guard(path):
    """!
    @brief Draw the memory guard of section 4.1 of the theory: the chain from the board to the verdict (left) and the law of the estimate against the unknowns for the three models with the limit of a 16 GiB machine at 60 % (right; the coefficients of `pcbthermal/memory.py` CONTINUOUS, no base and no time factor).
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(18, 5.8, 1, 2, ratios=[1.0, 1.15])
    a = axs[0]; a.set_xlim(0, 10); a.set_ylim(0, 10)
    a.text(5, 9.6, "from the cell to the verdict", ha="center", fontsize=9, fontweight="bold")
    steps = (("board + cell: plan grid nx ny", "#e8e8e8"),
             ("cheap lower bound of N (one node per copper layer\nand plan cell): refuse at once if it is over the limit", "#cfe3f5"),
             ("exact count N (copper sampled), t = N / (nx ny),\nt_eff = min(t, nx ny / t)", "#cfe3f5"),
             ("estimate = base + safety x factor x via x k1 t_eff^a N (N/Nref)^(p-1)\nfactor 1 steady, 2 time run or profile; via = 1 + 0.10 (1 - exp(-F/500))\nfor the FVM and FDM with vias (F: cells of the via footprints)", "#fdeeb4"),
             ("limit = fraction (60 %) x physical memory\nok, slow (above 30 s predicted) or refuse", "#f4b6b6"))
    for i, (txt, col) in enumerate(steps):
        y = 7.5 - i * 1.75
        dk.box(a, 0.3, y, 9.4, 1.15, txt, color=col, size=7.5)
        if i < len(steps) - 1:
            dk.arrow(a, 5, y, 5, y - 0.6)
    a = axs[1]
    # Coefficients of memory.CONTINUOUS: k1 (bytes at Nref, t_eff = 1), p, a, safety (the figure is drawn without the program)
    law = {"FVM": (1469.0, 1.24, 0.79, 1.40), "FDM": (1228.0, 1.34, 1.03, 1.24), "3D solid": (1063.0, 1.30, 0.98, 1.30)}
    n = np.logspace(4.7, 6.4, 200)
    for (name, (k1, p, e, s)), t, col, ls in ((("FVM", law["FVM"]), 2, dk.BLUE, "-"), (("FVM", law["FVM"]), 6, dk.BLUE, "--"),
                                              (("FDM", law["FDM"]), 4, "#3a8a3a", "-"), (("3D solid", law["3D solid"]), 6, dk.HEAT, "-")):
        a.plot(n, s * k1 * t ** e * n * (n / 5e5) ** (p - 1.0) / 1e9, color=col, ls=ls, lw=2, label=f"{name}, t_eff = {t}")
    # The via term of the FVM and FDM saturates at 1 + VIA_GAIN = 1.10 (memory.VIA_GAIN): the board with thousands of via footprint cells
    k1, p, e, sf = law["FVM"]
    a.plot(n, 1.10 * sf * k1 * 6 ** e * n * (n / 5e5) ** (p - 1.0) / 1e9, color=dk.BLUE, ls="-.", lw=1.5, label="FVM, t_eff = 6, with vias (x 1.10)")
    lim = 0.6 * 16 * 2 ** 30 / 1e9
    a.axhline(lim, color="k", ls=":", lw=1.5)
    a.text(5.5e4, lim * 1.04, f"limit: 60 % of 16 GiB = {lim:.1f} GB", fontsize=8)
    a.set_xscale("log"); a.set_yscale("log"); a.axis("on"); a.grid(alpha=0.3, which="both")
    a.set_xlabel("unknowns N"); a.set_ylabel("estimated peak (GB), safety factor included")
    a.set_title("the law (illustrative of the shape; bytes of the algorithm, fitted on 67 points of one machine):\nthicker graphs and more unknowns cost more than linearly", fontsize=8.5)
    a.legend(fontsize=7.5, loc="upper left")
    dk.save(fig, path, "The memory guard")


def gerber_sampling(path):
    """!
    @brief Draw the sampling of the Gerber coverage (theory 1.6): a thin line against the sub-pixel sample centres (left), the area error against the width over the sample spacing with its worst case s/w and the mean over the offset (middle), and the memory of the rasteriser against the size of the layer (right).
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(18, 5.2, 1, 3, ratios=[1.0, 1.0, 1.0])
    # Left: horizontal line of width w, rows of samples at spacing s (here w = 1.5 s), two offsets of the lattice
    a = axs[0]; a.set_xlim(0, 10); a.set_ylim(0, 11); a.axis("off")
    a.set_title("a line of width w = 1.5 s seen by the samples", fontsize=9)
    s = 1.0; w = 1.5
    for k, (off, col, lab) in enumerate(((0.2, dk.BLUE, "offset A: 2 rows hit, area 2 s = 1.33 w"), (0.7, dk.HEAT, "offset B: 1 row hit, area 1 s = 0.67 w"))):
        y0 = 7.2 - k * 3.6
        a.add_patch(Rectangle((0.5, y0), 9, w, color="#bbbbbb", lw=0))
        for yy in np.arange(y0 - 1.0 + off, y0 + w + 1.0, s):
            hit = y0 <= yy <= y0 + w
            a.plot(np.arange(1, 9.6, s), [yy] * len(np.arange(1, 9.6, s)), ls="none", marker="o", ms=3.5, color=col if hit else "#999999", mfc=col if hit else "none")
        a.text(0.5, y0 + w + 0.5 if k == 0 else y0 - 1.3, lab, fontsize=8, color=col)
    # Middle: area error of one line against w/s, worst case and mean over the offset (computed here, no program)
    a = axs[1]
    a.axis("on")
    ratio = np.linspace(0.3, 6.0, 600) + 1e-4   # off the integers, where float rounding of the lattice would spike
    worst = np.zeros_like(ratio); mean = np.zeros_like(ratio)
    offs = np.linspace(0, 1, 400, endpoint=False)
    for i, r in enumerate(ratio):
        # Number of samples (spacing 1) inside an interval of length r starting at a random offset
        n = np.floor(offs + r) - np.floor(offs)
        err = (n - r) / r
        worst[i] = np.max(np.abs(err)); mean[i] = np.mean(err)
    a.plot(ratio, 100 * worst, color=dk.HEAT, lw=2, label="worst offset")
    a.plot(ratio, 100 * np.minimum(1.0 / ratio, 1.0), color="k", ls=":", lw=1.2, label="s / w (the bound)")
    a.plot(ratio, 100 * mean, color=dk.BLUE, lw=2, label="mean over the offset (no bias)")
    a.axvline(2, color="#888888", ls="--", lw=1); a.text(2.05, 80, "warning below\nw = 2 s", fontsize=8)
    a.set_xlabel("width of the feature over the sample spacing, w / s"); a.set_ylabel("area error of one feature (%)")
    a.set_ylim(-20, 105); a.grid(alpha=0.3); a.legend(fontsize=7.5, loc="upper right")
    a.set_title("the area of a thin feature: worst case s / w, mean zero", fontsize=9)
    # Right: bytes against the pixels of a layer (constants of pcbthermal/gerber/raster.py)
    a = axs[2]
    a.axis("on")
    px = np.logspace(6, 8.6, 100)
    working = 90.0 * 2048.0 ** 2 * np.ones_like(px)  # 90 B per sub-pixel, one tile of 2048 x 2048
    for layers, ls in ((1, "-"), (4, "--")):
        a.plot(px, (px * layers + working) / 1e6, color=dk.BLUE, ls=ls, lw=2, label=f"{layers} layer(s) stored + one tile at work")
    a.plot(px, working / 1e6, color=dk.HEAT, lw=1.5, ls=":", label="working set of a tile (constant, 377 MB)")
    a.axvline(4e8, color="k", ls=":", lw=1.2); a.text(2.2e8, 600, "MAX_RASTER_PIXELS\n400 M", fontsize=7.5, ha="right")
    a.set_xscale("log"); a.set_yscale("log"); a.grid(alpha=0.3, which="both")
    a.set_xlabel("pixels of one layer"); a.set_ylabel("resident memory (MB)")
    a.set_title("the memory law: 1 B per stored pixel per layer + a constant working set\n(constants of the code; the operations add 600 B each at the parse peak)", fontsize=8.5)
    a.legend(fontsize=7.2, loc="upper left")
    dk.save(fig, path, "Gerber coverage sampling and memory")


def fem_mesh_section(path):
    """!
    @brief Draw the element and the mesh through the thickness of the finite-element comparison model (theory 4a, figure D1 of the design): the trilinear brick with its eight nodes and the 2 x 2 x 2 Gauss points (left), and a section of a four-copper-layer board with thin copper elements, graded laminate elements, a source in the top copper, films on every outer face and wall, and a via rod (right). Schematic, no numbers.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(16, 6.2, 1, 2, ratios=[0.8, 1.5])
    a = axs[0]; a.set_xlim(0, 10); a.set_ylim(0, 10); a.set_aspect("equal")
    # The brick in a simple oblique projection: bottom quad (0..3) counter-clockwise, top quad (4..7) shifted up and right
    b = np.array([[1.5, 1.5], [6.0, 1.5], [7.5, 3.3], [3.0, 3.3]])
    t = b + np.array([0.0, 4.0])
    for q in (b, t):
        a.add_patch(Polygon(q, closed=True, fc="#f3d9b1" if q is t else "#e8e8e8", ec="k", alpha=0.55))
    for i in range(4):
        a.plot([b[i, 0], t[i, 0]], [b[i, 1], t[i, 1]], "k-", lw=1)
        a.text(b[i, 0], b[i, 1] - 0.45, str(i + 1), ha="center", fontsize=8)
        a.text(t[i, 0], t[i, 1] + 0.3, str(i + 5), ha="center", fontsize=8)
    for q in (b, t):
        a.plot(q[:, 0], q[:, 1], "ko", ms=4)
    c = (b.mean(axis=0) + t.mean(axis=0)) / 2
    for dx in (-0.55, 0.55):
        for dy in (-0.45, 0.45):
            for dz in (-1.0, 1.0):
                a.plot(c[0] + dx * 1.6 + 0.3 * dz, c[1] + dy * 1.6 + dz * 0.9, "r+", ms=6)
    a.text(5, 9.4, "trilinear brick Q1: 8 nodes, one k = (kx, ky, kz) per element,\n2 x 2 x 2 Gauss points (red +), any mapped brick", ha="center", fontsize=8.5, fontweight="bold")
    a.text(5, 0.3, "T(x) = sum N_i(xi, eta, zeta) T_i, continuous across elements", ha="center", fontsize=8)
    a = axs[1]; a.set_xlim(0, 16); a.set_ylim(-1.5, 11); a.axis("off")
    x0, x1 = 1.5, 14.0
    y = 9.0
    rows = []
    gaps = (4, 4, 4)
    for lay in range(4):
        rows.append(("cu", y, 0.35)); y -= 0.35
        if lay < 3:
            n = gaps[lay]
            w = np.array([1.0, 1.4, 1.4, 1.0])[:n]
            w = w / w.sum() * 1.9
            for hh in w:
                rows.append(("gap", y, hh)); y -= hh
    for kind, ytop, hh in rows:
        a.add_patch(Rectangle((x0, ytop - hh), x1 - x0, hh, fc="#c97a2b" if kind == "cu" else "#d8e6c8", ec="k", lw=0.6))
    for xv in np.linspace(x0, x1, 15):
        a.plot([xv, xv], [y, 9.0], color="k", lw=0.3, alpha=0.5)
    # Source in the top copper, via rod, films
    a.add_patch(Rectangle((3.0, 8.65), 2.6, 0.35, fc="#e63946", ec="k", lw=0.8))
    a.text(4.3, 10.55, "source q (W/m3) in the top copper elements", ha="center", fontsize=7.5)
    a.add_patch(Rectangle((9.0, y), 0.6, 9.0 - y, fc="#a05a18", ec="k", lw=0.8, alpha=0.8))
    a.text(10.5, y - 0.45, "via rod (barrel copper)", ha="center", fontsize=7.5)
    a.set_ylim(-2.2, 11)
    for xv in np.linspace(2.0, 13.2, 8)[[0, 2, 3, 4, 6, 7]] + 0.3:
        dk.arrow(a, xv, 9.05, xv, 10.0, color="#1f77b4", width=1.1)
        dk.arrow(a, xv, y, xv, y - 0.9, color="#1f77b4", width=1.1)
    a.text(x1 - 0.2, 10.2, "film h_top on the face nodes", ha="right", fontsize=8, color="#1f77b4")
    a.text(x1 - 0.2, y - 1.25, "film h_bottom", ha="right", fontsize=8, color="#1f77b4")
    for ym in np.linspace(y + 0.4, 8.6, 6):
        dk.arrow(a, x1, ym, x1 + 0.9, ym, color="#1f77b4", width=1.1)
    a.text(x1 + 0.9, (y + 9.0) / 2, "h_side\non every\nwall slab", ha="left", va="center", fontsize=8, color="#1f77b4")
    a.text(x0 - 0.15, 8.8, "copper: thin elements,\nthe face nodes ARE the surface", ha="right", va="top", fontsize=7.5)
    a.text(x0 - 0.15, 6.5, "laminate: graded elements,\nfinest at the copper", ha="right", va="top", fontsize=7.5)
    a.set_title("section of a four-layer board: conforming slabs through the thickness (not to scale), film term inherent (no half-cell film in series)", fontsize=8.5)
    dk.save(fig, path, "The element and the mesh through the thickness")


def fem_slabs(path):
    """!
    @brief Draw the through-the-thickness layout of the mesh of the finite-element model (theory 4a, figure D3 of the design): a thin copper layer is one element, a thick copper plane several, a dielectric gap a graded stack (finest at the copper), a metal block on the top face a pad slab and block slabs over its own polygon only (partial slabs) with the films on the exposed face and on the walls, and a via barrel through the board slabs only. Schematic, not to scale.
    @param path Output file.
    @return None.
    """
    fig, a = dk.canvas(15.5, 6.8)
    a.set_xlim(-5.0, 17.5); a.set_ylim(-3.6, 11.5); a.axis("off")
    x0, x1 = 1.0, 15.0
    y = 7.0
    rows = []
    # (kind, thickness in drawing units, elements): thin copper 1, a thick inner plane 4, graded gaps 5
    spec = (("cu", 0.18, 1), ("gap", 1.6, 5), ("cu", 0.18, 1), ("gap", 1.0, 5), ("cu", 1.1, 4), ("gap", 1.6, 5), ("cu", 0.18, 1))
    for kind, th, n in spec:
        if kind == "cu":
            for _ in range(n):
                rows.append(("cu", y, th / n)); y -= th / n
        else:
            w = 1.4 ** np.minimum(np.arange(n), n - 1 - np.arange(n))
            w = w / w.sum() * th
            for hh in w:
                rows.append(("gap", y, hh)); y -= hh
    for kind, ytop, hh in rows:
        a.add_patch(Rectangle((x0, ytop - hh), x1 - x0, hh, fc=CU if kind == "cu" else "#d8e6c8", ec="k", lw=0.5))
    y_bot, y_top = y, 7.0
    # top block: a pad slab and block slabs over its own polygon only
    bx0, bx1 = 3.5, 8.5
    a.add_patch(Rectangle((bx0, y_top), bx1 - bx0, 0.12, fc="#f6c85f", ec="k", lw=0.6))
    for i in range(3):
        a.add_patch(Rectangle((bx0, y_top + 0.12 + i * 0.5), bx1 - bx0, 0.5, fc="#a9b8c8", ec="k", lw=0.6))
    a.text((bx0 + bx1) / 2, y_top + 3.0, "metal block: pad slab + block slabs\nover its polygon only (partial slabs)", ha="center", fontsize=8)
    # bottom block
    cx0, cx1 = 10.0, 13.5
    a.add_patch(Rectangle((cx0, y_bot - 0.12), cx1 - cx0, 0.12, fc="#f6c85f", ec="k", lw=0.6))
    for i in range(2):
        a.add_patch(Rectangle((cx0, y_bot - 0.12 - (i + 1) * 0.5), cx1 - cx0, 0.5, fc="#a9b8c8", ec="k", lw=0.6))
    # via barrel through the board slabs only
    a.add_patch(Rectangle((6.2, y_bot), 0.5, y_top - y_bot, fc="#a05a18", ec="k", lw=0.8, alpha=0.85))
    a.text(6.45, y_bot - 1.0, "barrel: board slabs only", ha="center", va="top", fontsize=7.5, bbox=dict(fc="white", ec="none", alpha=0.9))
    # films: free top face, exposed face of the block, walls, free bottom face, exposed face of the bottom block
    for xv in list(np.linspace(1.4, 3.1, 3)) + list(np.linspace(9.0, 14.6, 5)):
        dk.arrow(a, xv, y_top + 0.02, xv, y_top + 0.9, color="#1f77b4", width=1.1)
    for xv in np.linspace(4.0, 8.0, 4):
        dk.arrow(a, xv, y_top + 1.65, xv, y_top + 2.3, color="#1f77b4", width=1.1)
    a.text(12.0, y_top + 1.15, "film h_top on the free face\n(none under a block)", ha="center", fontsize=8, color="#1f77b4")
    for xv in np.linspace(1.6, 9.5, 5):
        dk.arrow(a, xv, y_bot - 0.02, xv, y_bot - 0.9, color="#1f77b4", width=1.1)
    for xv in np.linspace(10.3, 13.2, 3):
        dk.arrow(a, xv, y_bot - 1.15, xv, y_bot - 1.9, color="#1f77b4", width=1.1)
    a.text(11.75, y_bot - 2.5, "exposed face of the bottom block:\nh_face x fin ratio + h_extra", ha="center", fontsize=7.5, color="#1f77b4")
    for ym in np.linspace(y_bot + 0.2, y_top - 0.2, 7):
        dk.arrow(a, x1, ym, x1 + 0.7, ym, color="#1f77b4", width=1.1)
    a.text(x1 + 0.7, (y_bot + y_top) / 2, "h_side on\nevery wall\nslab", ha="left", va="center", fontsize=8, color="#1f77b4")
    a.annotate("copper up to 105 um:\none element", (1.6, 6.91), (-4.8, 8.6), fontsize=8, arrowprops=dict(arrowstyle="->"))
    a.annotate("a thick copper plane: several\nelements (up to 8 in 70 um steps)", (1.6, 3.5), (-4.8, 1.2), fontsize=8, arrowprops=dict(arrowstyle="->"))
    a.annotate("dielectric gap: graded elements,\nfinest next to the copper", (1.6, 6.0), (-4.8, 5.2), fontsize=8, arrowprops=dict(arrowstyle="->"))
    a.text(-4.8, -2.7, "the face nodes of the outer copper ARE the surface;\nthe film term is inherent (no half-cell film in series)", fontsize=8)
    dk.save(fig, path, "Through the thickness: copper, dielectric and block slabs")


def surface_readout(path):
    """!
    @brief Draw the section through a thick plate under a source (theory 1.2): the heat entering the top face, the film leaving the bottom face, the parabolic temperature profile through the thickness, and the three levels the program can read (surface, column mean = node, bottom face). Schematic, the profile is the parabola with illustrative fluxes.
    @param path Output file.
    @return None.
    """
    fig, axs = dk.canvas(12, 5.0, 1, 2, ratios=[1.2, 1.0])
    a = axs[0]
    a.set_xlim(0, 10); a.set_ylim(-1.6, 5.2)
    dk.layer(a, 0.5, 0.0, 9.0, 3.0, "#b8bec6")
    a.text(5.0, 0.55, "plate: thickness t, conductivity k", ha="center", fontsize=8.5)
    dk.layer(a, 3.5, 3.0, 3.0, 0.2, dk.HEAT)
    a.text(5.0, 4.75, "part: heat q_top enters the top face", ha="center", fontsize=8.5, color=dk.HEAT)
    for x in (3.9, 4.5, 5.0, 5.5, 6.1):
        dk.arrow(a, x, 4.5, x, 3.3, color=dk.HEAT, width=1.2)
    for x in (1.5, 3.0, 5.0, 7.0, 8.5):
        dk.arrow(a, x, 0.0, x, -0.9, color=dk.BLUE, width=1.2)
    a.text(5.0, -1.35, "film h: q_bot leaves the bottom face", ha="center", fontsize=8.5, color=dk.BLUE)
    a.plot([0.5, 9.5], [1.5, 1.5], "k--", lw=1)
    a.text(9.6, 1.5, "node =\ncolumn mean", fontsize=8, va="center")
    a.text(9.6, 3.0, "surface", fontsize=8, va="center", color=dk.HEAT)
    a = axs[1]
    z = np.linspace(0, 1, 200)
    q_top, q_bot = 1.0, -0.4                                       # Illustrative, in units of q t / k
    T = 0.0 - q_top * z + (q_top + q_bot) * z * z / 2.0
    T = T - T.mean() + 0.0
    a.plot(T, 1 - z, color=dk.HEAT, lw=2)
    a.axhline(0.5, color="k", ls="--", lw=1)
    a.axvline(0.0, color="grey", lw=0.8)
    d = float(T[0])
    a.annotate("", xy=(d, 1.0), xytext=(0.0, 1.0), arrowprops=dict(arrowstyle="<->", color=dk.HEAT))
    a.text(d / 2, 1.04, "t (2 q_top - q_bot) / 6k", ha="center", fontsize=8, color=dk.HEAT)
    a.text(0.02, 0.5, "column mean (the node)", fontsize=8, va="bottom")
    a.set_xlabel("temperature through the thickness (illustrative)")
    a.set_ylabel("height in the plate (top = 1)")
    a.set_title("surface = node + t (2 q_top - q_bot) / (6 k)", fontsize=9)
    a.set_xticks([]); a.set_ylim(-0.05, 1.15)
    dk.save(fig, path, "The surface read-out of a thick plate")


def fem_flow(path):
    """!
    @brief Draw the path of a project through the finite-element model (theory 4a, figure D4 of the design): the Problem and the memory guard, the refusals, the plan mesh, the extrusion through the slabs, the sources and films, the solve, the three read-outs and the results in the layout of the other models. Schematic, no numbers.
    @param path Output file.
    @return None.
    """
    fig, a = dk.canvas(15.5, 6.4)
    a.set_xlim(0, 31.4); a.set_ylim(0, 13); a.axis("off")
    w, h = 4.6, 2.2
    top = [(0.4, "Problem\n(board, zones, heaters,\nvias, blocks, h)", "#cfe3f5"), (5.6, "memory guard\nfemmesh.unknowns:\nexact count, verdict", "#f6e7b4"),
           (10.8, "plan mesh\nbreak lines, refined\nnear parts, via patches", "#cfe3f5"), (16.0, "extrusion\ncopper slabs, graded\ngaps, partial blocks", "#cfe3f5"),
           (21.2, "sources and films\nvolume source or face flux,\nplain h on every face", "#cfe3f5"), (26.4, "solve\ndirect (<= 30 000)\nor CG + pyamg", "#cfe3f5")]
    for x, t, c in top:
        dk.box(a, x, 8.4, w, h * 1.25, t, c, size=7.5)
    for i in range(len(top) - 1):
        dk.arrow(a, top[i][0] + w, 9.5, top[i + 1][0], 9.5, color="k")
    a.text(8.0, 12.3, "refused with the reason (ValueError):\nslanted or curved outline, block with a slanted side,\ntoo many break lines, cell below 0.02 mm, over the memory limit",
           ha="center", fontsize=7.5, color="#b02020", bbox=dict(fc="#fbe3e3", ec="#b02020", lw=0.8))
    dk.arrow(a, 8.0, 11.55, 8.0, 11.2, color="#b02020")
    a.text(26.4 + w / 2, 12.3, "pyamg missing and a mesh above the direct limit:\nthe model is skipped, the others answer", ha="center", fontsize=7.5, color="#b02020", bbox=dict(fc="#fbe3e3", ec="#b02020", lw=0.8))
    dk.arrow(a, 28.7, 11.85, 28.7, 11.2, color="#b02020")
    dk.arrow(a, 28.7, 8.4, 28.7, 6.6, color="k")
    reads = [(3.0, "column\nvolume mean of the field through each copper layer per cell:\nthe headline (t_max, T, part rows)", "#ffe9a8"),
             (12.0, "surface\narea mean on the outer faces of the outer copper:\narrays T_surface (resolved)", "#ffd9d9"),
             (21.0, "point\nhottest node of the mesh:\nextras t_max_point, T_point", "#e8e8e8")]
    for x, t, c in reads:
        dk.box(a, x, 3.6, 7.6, 2.8, t, c, size=7.5)
        dk.arrow(a, x + 3.8, 6.6, x + 3.8, 6.4, color="k")
    a.plot([3.0 + 3.8, 28.7], [6.6, 6.6], color="k", lw=1.0)
    dk.box(a, 5.0, 0.4, 21.0, 1.8, "SteadyResult of the program: T per layer on the run grid, heat by path (top, bottom, edge, blocks), energy balance,\nblock_T, warnings: the same layout as the 3D solid, so the tables, reports, the computed-h loop and the top-path split work unchanged", "#d9efd9", size=7.5)
    for x in (6.8, 15.8, 24.5):
        dk.arrow(a, x, 3.6, x, 2.2, color="k")
    dk.save(fig, path, "From a project to a finite-element solution")


def main(only=None):
    """!
    @brief Draw and save the figures of this folder.
    @param only Optional set of figure numbers to draw (default: all); from the command line the numbers are the arguments.
    @return None.
    """
    OUT.mkdir(parents=True, exist_ok=True)
    only = set(only or ())
    for k, (name, fn) in enumerate((("layered_idealisation", layered_idealisation), ("fvm_cell", fvm_cell), ("fdm_nodes", fdm_nodes),
                                    ("solid3d_slabs", solid3d), ("lumped_rings", lumped_rings), ("analytic_modes", analytic_modes),
                                    ("theta_method", theta_method), ("heat_transfer", heat_transfer), ("part_runaway", part_runaway),
                                    ("profile_decision", profile_decision), ("metal_block", metal_block),
                                    ("foster_chain_planned", foster_chain), ("heatsink_scaling_planned", heatsink_scaling),
                                    ("virtual_jedec_planned", virtual_jedec), ("import_to_power_planned", import_to_power),
                                    ("multigrid_planned", multigrid), ("air_gap", air_gap), ("level_chain", level_chain),
                                    ("plate_spreading", plate_spreading), ("continuum", continuum), ("coverage", coverage),
                                    ("verification_ladder", ladder), ("orientation", orientation), ("architecture", architecture),
                                    ("legacy_vs_current", legacy), ("time_results", time_results), ("input_checks", input_checks),
                                    ("curved_boards", curved_boards), ("prepreg", prepreg), ("why_fvm_analytic_agree", why_agree)), start=1):
        if not only or k in only:
            fn(OUT / f"fig_{k:02d}_{name}.png")
    # The diagrams added for the rewrite of docs/theory.md continue the numbering (fig_42 is a data figure of make_figures.py)
    for k, name, fn in ((38, "document_map", document_map), (39, "stackup_slabs", stackup_slabs), (41, "block_section", block_section), (44, "laminate_nodes", laminate_nodes), (45, "problem_to_model", problem_to_model), (46, "memory_guard", memory_guard), (47, "gerber_sampling", gerber_sampling), (49, "fem_mesh_section", fem_mesh_section), (50, "surface_readout", surface_readout), (51, "fem_slabs", fem_slabs), (52, "fem_flow", fem_flow)):
        if not only or k in only:
            fn(OUT / f"fig_{k:02d}_{name}.png")


if __name__ == "__main__":
    main({int(x) for x in sys.argv[1:]})
