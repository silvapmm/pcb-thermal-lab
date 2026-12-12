# PCB Thermal Lab

<img src="ico/png/pcb-board_128.png" alt="PCB Thermal Lab icon" width="96" align="right">

[![Version](https://img.shields.io/badge/version-2.9.0-4f46e5)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-4614%20passed-2da44e)](tests)
![Python](https://img.shields.io/badge/python-3.13-3776ab)
[![Licence](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
![Platforms](https://img.shields.io/badge/platforms-macOS%20(tested)%20%7C%20Windows%20%7C%20Linux%20(CI%20self--test)-555)

Platforms: the whole test battery runs on macOS only. The Windows and Linux evidence is the self-test of the release workflow (an offscreen start of each package that opens the main window and solves a board, `packaging/README.md`); no person has used the program on Windows or Linux.

Thermal simulation of printed circuit boards. Draw copper zones, heaters, vias and heatsinks on a multi-layer board, run the models and inspect temperatures,
gradients, hotspots, component junction temperatures and the heat evolution in time.

## Documentation and downloads

| | |
| :-- | :-- |
| **Download the program** | [Releases page](https://github.com/silvapmm/pcb-thermal-lab/releases): packages for Windows, macOS (Apple silicon) and Linux, no Python needed (see [Download](#download)) |
| **User manual** | Markdown: [`docs/USER_MANUAL.md`](docs/USER_MANUAL.md) (installation, a tour of the window with numbered screenshots, tutorials, every setting, the results, the command line). PDF: [latest release](https://github.com/silvapmm/pcb-thermal-lab/releases/latest/download/PCB-Thermal-Lab-User-Manual.pdf) or [this version, 2.9.0](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-User-Manual.pdf) (attached to each release from 2.9.0 on) |
| **In the program** | **Help - User guide** (`F1`), the same text as [`pcbthermal/help/index.html`](pcbthermal/help/index.html) |
| **What changed** | [`CHANGELOG.md`](CHANGELOG.md) (release notes), [`docs/versions.md`](docs/versions.md) (every version, how it was tested, what is planned) |
| **How it works** | [`docs/models.md`](docs/models.md) (the models and which to use), [`docs/theory.md`](docs/theory.md) (every equation and approximation), [`docs/calculators.md`](docs/calculators.md) (the Power Calculator) |
| **How far to trust it** | [`docs/validation.md`](docs/validation.md): the same scenarios in every model, against independent solutions |
| **Examples** | [`examples/`](examples) (example boards, power profiles from CSV files in [`examples/csv_profiles`](examples/csv_profiles)) |
| **Questions, bugs, files from your CAD tool** | [Issues](https://github.com/silvapmm/pcb-thermal-lab/issues) |
| **Licence** | MIT, [`LICENSE`](LICENSE) (see "Author and license" below) |

## Features

**Modelling**
- **Six models on one board description** (finite volumes, finite differences, 3D solid, thermal network, analytical series and finite elements; the finite differences, the 3D solid and the finite elements are off by default and cross-check the others; the finite elements run in steady state and, since 2.9.0, in time too, the animation and the power profiles (`--model fem`, `transient --model fem`): resolved surface of thick copper, hollow vias, the thickness of the board resolved in time; pyamg optional), cross-checked against each other and against an independent 3D solid, each reporting an exact energy balance.
- **Stack-up**: a simple mode (equal layers, one laminate) and an **advanced mode** with a thickness per copper layer and a thickness and material per dielectric (FR-4, polyimide, PTFE-ceramic, metal-core, alumina, AlN presets), in **every model**, with a **cross-section diagram** in µm and mm and typical stack-ups of 1 to 12 layers with inner copper of 0.5 oz (default) or 1 oz.
- **Any board shape**: an outline polygon (presets, vertex table, drawing tool) in the FVM, FDM and 3D solid.
- **Parts**: junction temperature from a datasheet resistance (worst case), junction limit with margin and power limit, ψJB estimate, a power that grows with temperature (with runaway detection) and a **heatsink on the package** (θJC(top) + interface + θSA).
- **Metal blocks** (heat spreaders with an interface resistance, optional fins) in every model (the LPTN and Analytic have them in steady state only), plated vias (hollow or filled), heatsinks.
- **Computed heat transfer coefficients**: natural or forced convection plus radiation from the board temperature, with a calibration multiplier; the vertical-board correlation has a general and a laminar form (`Board.natural_form`; the laminar form is the default of new projects, old files keep the general one, and a low face Rayleigh number is warned).
- **Power profiles**: square waves and CSV tables per heater, averaged or simulated in time automatically (a part over bare laminate is read at its face; a fast wave on a part with copper under it is held at its average power with its temperature wave, computed in closed form from the layers, added at the heater); animation of the heat evolution with GIF export (since 2.9.0 the animation steps in Crank-Nicolson with a damped start, the first frames in quarter steps; implicit Euler stays in the Scheme box).

**Tools**
- **Power Calculator** (with a *Board description* level that adds the doubt about how the board is drawn to the best / nominal / worst band): the power of a part from a temperature measured on the board ring, under the part, in the junction or on the top of the package (by the drawn board, or from a datasheet ψ/θ parameter); checked on one datasheet's own board (TI CSD17308Q3, within 2.4 % of the power), the JEDEC 2s2p row an indication only (`docs/calculators.md`).
- **Interface**: the Simulation settings are grouped by the models they serve, with one name per model everywhere (FVM, FDM, 3D solid, FEM, LPTN, Analytic); °C for temperatures and K for differences; a Summary table that names its read-outs (`Tmax °C (column)`, `Tmax °C (surface)`, `ΔT K`, the energy balance in percent; a Preferences setting puts the same table in the report text too); the run state in the status bar; a first-step hint on an empty board and a note on each Results page before the first run. The dock panels are collapsible boxes remembered between sessions; the **Warnings (N)** accordion has a severity dot and the element label that selects the element; the layer keys `L` / `Shift+L` and `0` to `9` work in every context; the hot and the coldest point are ringed on the maps; the Profiles tab draws a cut overlay.
- **Interactive editor** (PySide 6): rectangles and polygons, rulers and a scale bar, a **Filter elements** box above the element tree (`Ctrl+F`), undo/redo, background photo, dark and light themes, a tooltip on every field.
- **Simulations run in a separate process**: the window never freezes, a run can be **cancelled** at any moment (the Run button turns red and reads Stop; the status bar gives the stage and the seconds, then keeps the result line) and nothing is left running when you close the program. **File - Open recent** lists the last eight projects; every field has a name for screen readers.
- **Built-in help**: an HTML user guide (**Help - User guide**, `F1`), an About box, and a keyboard shortcut list.
- **Memory guard**: the memory of every finite model (FVM, FDM, 3D solid, FEM) is estimated from its unknown count before anything is allocated; a run above the **Memory limit** (Preferences, 60 % of the physical memory by default) is refused with the cell that fits, the solver panel shows the verdict and Auto picks a cell that fits.
- **Gerber reader** (`pcbthermal.gerber`, used by **File - Import Gerber board**, `docs/models.md` 19.4): our own reader of Gerber RS-274X with X2 attributes, Excellon, XNC and X2 drill files, the board outline, layer-function detection and ZIP sets, with the copper rasterised to a one-byte coverage per pixel; refuses what it cannot draw naming the file and the feature (`docs/models.md` 19, `docs/theory.md` 1.6). It also recognises which CAD program wrote a set of files (KiCad, Altium, EAGLE, Allegro and others) from their headers, only to propose layer names, never to decide (`docs/models.md` 19.3).
- **Gerber import window** (**File - Import Gerber board**, three steps: files and layers, parts, model): parts from the paste layers, the placement file and X3 component layers, with the heat source shaped as the exposed pad or tab (proposed for QFN, DFN, SOT-223, DPAK), the convex hull or the bounding box; plated holes become vias; re-import with Replace, Update or Add files keeps what you did in the editor; a project with imports is saved in **project format 2** (needs 2.5.0 or later; older programs refuse it, `.bak` copies are kept). The user guide has a walkthrough, a glossary of the warnings and a table of what is validated and what is not.
- **Imported copper**: the copper of each layer from the files, mapped to the finite-volume and finite-difference conductances by the flow-based faces on the laminate-reduced sheet (View - Imported copper draws it in the editor); the LPTN and Analytic models read the copper only as the average of a cell, so the pads and narrow tracks of small parts are invisible to them, and they warn that they read too cool (on 42 parts of three imported boards 25 to 82 % and 17 to 77 % at a 0.5 mm cell; a sample, not a bound).
- **Difference view** (display only, steady state): the Temperature tab draws the map of one model minus a reference model (default the FVM) in K, both read with the same definition (the column mean of the layer shown, or the surface), on a symmetric red-blue scale centred on zero with the largest and smallest difference ringed; a line under the controls says whether the gap between the two hottest points is usual for that pair of models, against the ranges the validation measured (FDM, Analytic, LPTN, 3D solid and FEM against the FVM), in the warning colour when it is not. No number of any model changes.
- **Views of the result maps**: Current, Smooth and Terrain (relief with contour lines), the copper of the layer under the map with an adjustable opacity, and all layers in a 2 x 2 grid (display only). One **Layer** box in the main tool bar is the drawing layer, the layer of the map on the board and the layer of every Results map (Temperature adds All layers, All (2 x 2) and the metal block); the model name in the card of the map on the board opens a menu of the models.
- **Display control** (display only): the **Map** button (key `T`) shows the temperature map on the board (a card with the model, the maximum and the minimum, and a ring on each point), and the **Display** button of the tool bar sets how every map is drawn: Underlay (nothing, the copper or the background image; only the entries valid for the project), Map opacity (default 70 %), View (Current, Smooth, Terrain), Contour every and Colour map. One choice for the Temperature and Gradients maps, the Animation and the board.
- **Surface read-out beside the column mean (always)**: the outer-face temperature (an estimate) is always computed and always shown beside the layer mean for every steady FVM, FDM, Analytic, 3D solid and FEM result (an estimate for the FVM, FDM, Analytic and the 3D solid on one slab, computed from the slabs for the 3D solid above 105 µm, resolved for the FEM; the Lumped gives only a measured upper value for the through-thickness term, never a temperature), on any board and any copper thickness, with no threshold and no switch (on 35 µm copper the difference is milli-kelvin and is written out in K and % of the rise); graphs and maps draw the column mean, the surface is one click away in the Layer box (Surface (top) and Surface (bottom), always listed); the part table has one surface column; surface files (`surface_<model>.csv`, seven earlier columns then model, kind and FEM node value) written by Export results to a folder and, from the command line, only on request (`run --surface-files`); the hotspot, zone and part tables are CSV files too, every temperature column named by its read-out (`T_max_column_c`, `T_max_surface_c`, `T_max_point_c`), the hotspot table gives the hottest surface (and, for the FEM, the hottest node) of the hot area beside its column maximum, and the Difference view exports its statistics (**Export statistics…**); Tj, margins and every table stay on the layer mean; the Lumped and the time simulation say n/a. Explained in the user guide ('Surface temperature and column mean'), `docs/models.md` 4b.1 and 4b.2, `docs/theory.md` 1.2c and the decisions in `releases/2.8.0/fem-model/SURFACE_DECISIONS.md`; numbers in `docs/validation.md` 55.6.
- **Input checks**, live under the Run button (one line per warning, the full measured text on hover): heater off the board, no copper under a heater, a copper edge crossing a heater, a neck of the outline too narrow, the limits of the selected models and the via warnings; a part with a corner of its footprint on bare laminate (FVM, FDM, 3D solid, FEM) and the LPTN over a part whose copper coverage varies round it, a FEM power-profile stretch shorter than its gap mesh follows; what only a run can know (thick plates, close fins, low Rayleigh number, the LPTN zone model) is added to the Results summary.
- **Laminate options**: the longest sub-gap and the most sub-gaps of the laminate between copper nodes (FVM and FDM; Simulation panel and `run --laminate-s-max-mm`, `--laminate-n-max`).
- **Command line and Python API** for scripts and parameter sweeps; project files in plain JSON that store every parameter (saved atomically, with a `.bak` copy when a save changes the format; a project with imported boards uses format 2 and needs 2.5.0 or later).

![Editor](docs/images/editor.png)

![Gerber import, step 2: parts from the paste layer, the RP2040 chip with its exposed pad as the heat source](docs/images/import_step2.png)

![The imported RP2040 board in the editor, with the copper drawn and the live Warnings (7) box of the Simulation settings, one closed row per warning with a severity dot and the label of its element at the end, and the first one opened](docs/images/editor_warnings.png)

![The imported board in the editor (light theme)](docs/images/editor_imported.png)

![Temperature of the imported board (FVM)](docs/images/results_temperature_imported.png)

*All screenshots are in the light theme (the dark theme is one View menu item away). The screenshots of an imported board show the RP2040 minimal design (Raspberry Pi, BSD-3-Clause), imported from its Gerber files and drawn by `examples/make_screenshots.py --import <folder>`.*

![Stack-up](docs/images/stackup.png)

![Stack-up with the inner copper set to 1 oz](docs/images/stackup_inner_copper.png)

![Power Calculator with the board description and the terms of the band](docs/images/calculator_design.png)

![Environment panel: computed heat transfer, vertical board and its natural convection form](docs/images/environment_natural_form.png)

![Board outline drawn in the editor](docs/images/outline.png)

![Board outline](docs/images/outline_temperature.png)

![Temperature](docs/images/results_temperature.png)

![Difference view: the LPTN minus the FVM on the example board, the verdict line under the controls](docs/images/results_difference.png)

![Components tab: the statistics of every part, with a line that names the reference model](docs/images/results_components.png)

![Models tab: the temperature under every part in the six models, the reference first, and the whole board in every model](docs/images/results_models.png)

![Animation tab: the heat-up of the example board, frame at 55 % of the run](docs/images/animation.png)

![Temperature tab with Layer All (2 x 2), View Smooth and Underlay Copper on the 4-layer example board](docs/images/results_views.png)

![Temperature tab, View Terrain with contour lines every 5 K](docs/images/results_terrain.png)

![Profiles tab: temperature along a cut with the cut overlay, the board picture and the map with the cut line](docs/images/results_profile_cut.png)

![Animation tab with View Smooth and Underlay Copper](docs/images/animation_underlay.png)

![The map on the board: the card with the model, max and min, the two rings and the colour bar](docs/images/editor_overlay.png)

![The Display popover opened from the Board tab](docs/images/display_popover.png)

![A hand-drawn board over a background image (a generated test sketch)](docs/images/editor_background.png)

Every equation, discretisation and approximation of every model is in [`docs/theory.md`](docs/theory.md); the auxiliary calculators (today the Power Calculator, with its checks against datasheets) in [`docs/calculators.md`](docs/calculators.md).

What is new in each version: see [`docs/versions.md`](docs/versions.md) (summary at the top) and [`CHANGELOG.md`](CHANGELOG.md).

## Which model should I use?

| Model | Advantage | Apply it to | Error on the rise vs an independent finite-element solid (`docs/validation.md` 3) | Time (example board) |
| :-- | :-- | :-- | :-- | :-- |
| **FVM** (finite volumes) | reference, any geometry, full field, transient and animation | final answers, any board with a warning, via arrays, heat-up behaviour | 0.1 to 0.5 % (within about 1 % on a one-sided pad no larger than the heater, against converged finite elements) | 0.13 s (1 mm) |
| **FDM** (finite differences) | the same equations on grid points, independent check of the FVM | comparing discretisations (steady state, animation, power profiles) | 0.5 to 1.1 % (up to 1.8 % with a metal block) | 0.12 s |
| **3D solid** (finite volumes in 3D) | real slabs for every copper layer (several for copper above 105 µm) and gap, vias with their copper area, metal blocks; no "one node per layer" assumption | checking the layered models on your own board (small pads, copper edges, thick blocks); steady state only | 0.1 to 1.6 % (+2.3 to +4.9 % on one-sided pads at a 1 mm cell, too hot) | 0.1 to 10 s |
| **FEM** (finite elements, off by default, `--model fem`) | several elements through thick copper (the resolved surface), conforming hollow vias, the film on the real face; no "one node per layer" assumption | thick plates and blocks, hollow vias under a part, the first seconds after a power step (with the default mesh the one to believe from about 0.3 s), checking the other models; steady, animation and power profiles (never decides a profile); needs pyamg above 30 000 unknowns | the reference of the comparison: on the 14 plain boards of the campaign the FVM reads -0.3 to +1.4 % and the 3D solid +0.1 to +2.2 % of its rise at 1 mm (`docs/validation.md` 56.1); surface of case 2 of Muzychka et al. within 0.05 K | seconds (2 s at 84 000 unknowns, 8 s at 315 000, with pyamg) |
| **LPTN** (thermal network) | fastest, built from the real footprint and outline, several heaters heat each other; a part over a dense group of vias has the footprint in two zones (core and rest), on a 0.5 mm cell | design exploration, parameter sweeps, ranking layouts | 0.1 to 4.5 % (−4.5 % on a 20 mm one-sided pad, within 2.2 % on the other three boards) | about 10 ms |
| **Analytic** (cosine series) | exact on uniform boards, independent of the FVM, shows the physics | quick estimates with solid planes, checking the FVM, teaching | 0 to 1.5 % on uniform boards and with vias, 24 % with a small copper pad | about 50 ms without vias, a few tenths of a second with vias |

The lumped network and the analytic series need a rectangular board: on a board with an outline they run on the rectangle of the same area (the Results summary says so with a warning); every model reads the advanced stack-up.

Rule of thumb: run them all (`--model compare`); if they agree within about 5 % and there are no warnings the numbers are consistent; if not, trust the FVM.
**No model has been compared with a measurement of a physical board yet**; see the limits in [`docs/validation.md`](docs/validation.md).

## Download

The packages of each release are on the [Releases page](https://github.com/silvapmm/pcb-thermal-lab/releases/latest) (the newest one), each with `SHA256SUMS.txt` and the exact Qt and PySide source (the packages use Qt under the LGPL-3.0). Unzip and run; nothing is installed and Python is not needed. Direct links of version 2.9.0:

| System | Package (2.9.0) | Requirement | First start |
| :-- | :-- | :-- | :-- |
| Windows x64 | [`PCB-Thermal-Lab-2.9.0-windows-x64.zip`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-2.9.0-windows-x64.zip) | Windows 10 or 11 (64-bit) | SmartScreen, see below |
| Linux x64 | [`PCB-Thermal-Lab-2.9.0-linux-x64.tar.gz`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-2.9.0-linux-x64.tar.gz) | glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+, Fedora 36+) | system libraries, see below |
| macOS Apple silicon | [`PCB-Thermal-Lab-2.9.0-macos-arm64.zip`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-2.9.0-macos-arm64.zip) | macOS 14 or newer, Apple silicon only | Gatekeeper, **Open Anyway** (below) |

Checksums of every package: [`SHA256SUMS.txt`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/SHA256SUMS.txt). The user manual as a PDF: [PCB-Thermal-Lab-User-Manual.pdf](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-User-Manual.pdf) (Markdown: [`docs/USER_MANUAL.md`](docs/USER_MANUAL.md)). The packages are **not signed**, so the first start asks for a confirmation:

- **Windows**: SmartScreen says "Windows protected your PC": More info, Run anyway. Do not unpack into a very deep folder.
- **macOS** (macOS 14 or newer: the PySide6 6.12 wheel is built for macOS 14): Gatekeeper blocks the first start ("Apple could not verify ..."): click Done, then open System Settings, Privacy & Security, and under Security click **Open Anyway** for PCB Thermal Lab (the button stays for about an hour after the blocked start), confirm with your login password and click Open. Since macOS 15 (Sequoia) the old right click, Open no longer bypasses Gatekeeper. Or, in a terminal, once: `xattr -dr com.apple.quarantine "PCB Thermal Lab.app"`.
- **Replacing the Qt libraries** (`REPLACING-QT.txt`): the swap was checked on macOS only; it was not tried on Windows or Linux.
- **Linux** (built on Ubuntu 22.04: needs glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+, Fedora 36+); older distributions (Ubuntu 20.04, Debian 11, RHEL/Rocky 8-9) are not supported by this package: run from source with pip instead; it expects a normal Linux desktop and uses the system's own GLib, D-Bus, fontconfig, FreeType, libstdc++ and X11 libraries; only the xcb-util and xkbcommon libraries come in the package): `tar xzf` and run `PCB-Thermal-Lab`. If it does not start, install the system packages: on Debian or Ubuntu `sudo apt install libegl1 libgl1 libglib2.0-0 libdbus-1-3 libfontconfig1 libx11-xcb1 libxkbcommon0 libxcb-randr0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxcb-glx0 libxcb-render0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0` (a desktop has them already); the Fedora and Arch names are in `packaging/README.md`.

`PCB-Thermal-Lab --selftest` (on Windows the `-cli` program prints it) checks the package: imports, files, window, a solve through the calculation process and the energy balance. Each package carries `LICENSE`, `NOTICE.txt`, `SOURCE-OFFER.txt`, `REPLACING-QT.txt` and the `licenses/` folder (see "Author and license"). How the packages are built and what the workflow does: [`packaging/README.md`](packaging/README.md).

## Install

```sh
git clone https://github.com/silvapmm/pcb-thermal-lab.git
cd pcb-thermal-lab
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt     # numpy, scipy, matplotlib, PySide6, pyamg, pytest
```

## Use

```sh
.venv/bin/python -m pcbthermal gui                                         # application
.venv/bin/python -m pcbthermal convert board.pcbt.json board.pcbtz         # project package (a ZIP: project, image and, on request, the Gerber and placement files); every command reads a .pcbtz
.venv/bin/python -m pcbthermal run examples/example_board.pcbt.json        # command line: all models, report, plots (--model compare adds the FDM, the 3D solid and the finite elements)
.venv/bin/python -m pcbthermal run --duration cycles --cycles 4 examples/profile_board.pcbt.json
.venv/bin/python -m pcbthermal transient examples/example_board.pcbt.json --gif   # animation
.venv/bin/python -m pcbthermal solvers examples/example_board.pcbt.json    # direct matrices vs CG vs SOR
.venv/bin/python -m pcbthermal run examples/example_board.pcbt.json --memory-fraction 0.5   # limit of this run; exit code 3 if a model is refused (PCBTHERMAL_MEMORY_BYTES states the memory when it is not visible)
.venv/bin/python -m pcbthermal run examples/example_board.pcbt.json --laminate-s-max-mm 0.2 --laminate-n-max 8 --natural-form laminar
.venv/bin/python -m pcbthermal --version
.venv/bin/python -m pytest -q tests
```

```python
from pcbthermal import Problem, SolverOptions, simulate

p = Problem.new(width_mm=100, height_mm=80, layers=4)
p.add_full_copper().add_heater(1, 4.0, rect=(30, 35, 40, 45), name="U1", theta=6.0)
sim = simulate(p, SolverOptions(cell_mm=1.0))
print(sim.to_markdown())          # models, errors against the reference, warnings
sim.save("results")               # report, JSON, CSV fields, figures
```

![Summary](docs/images/results_summary.png)

![Summary of an imported board, with its notes and warnings](docs/images/results_summary_imported.png)

![Power profile](docs/images/power_profile.png)

![Time simulation](docs/images/results_power_profile.png)

## Help us test your CAD tool

PCB Thermal Lab reads Gerber, Excellon and placement files with its own reader, and recognises the program that wrote them from the headers of the files. It was tested on files from KiCad, Altium, EAGLE, Allegro, Xpedition and several others (the honest list, with the number of sample sets of each, is in `docs/models.md` 19.3). Not tested: Zuken CR-8000 and CR-5000, CADSTAR, PADS Professional, Allegro X, OrCAD X, a recent Xpedition, EasyEDA Pro, Horizon. If you use one of them or a version we have not seen, a sample helps more than anything else.

* **What to send**: one complete fabrication output (Gerber, drill and placement files, and the output settings if you can) of a board you are free to share, such as a demonstration or open-hardware board. If you cannot share a board, the first 30 lines of one copper Gerber and one drill file are already useful. Remove or replace anything private first (file headers may hold a user name, a computer name or a folder path).
* **How**: open an issue on the project's GitHub page and attach the files, or say there how you would rather send them. The program never uploads anything: no file leaves your computer unless you send it.
* **What we do with it**: we only read which program wrote the files and how it writes them (the header lines, the units and formats, the names of the layers) and check that the reader understands them. We do not commit your files to the repository or publish them; we keep only the counts and the conventions we learned, and we credit you if you wish. Tell us the licence under which we may keep the files for testing.

## Documentation

**User manual**: [`docs/USER_MANUAL.md`](docs/USER_MANUAL.md) (installation, a tour of the window, step-by-step tutorials, every setting, the results, the command line, troubleshooting) and its PDF, [`PCB-Thermal-Lab-User-Manual.pdf`](https://github.com/silvapmm/pcb-thermal-lab/releases/latest/download/PCB-Thermal-Lab-User-Manual.pdf), attached to each release from 2.9.0 on (build it yourself with `.venv/bin/python -m tools.manual.build_manual_pdf` after `pip install -r requirements-docs.txt`).

In the program: **Help - User guide** (`F1`; the same file is `pcbthermal/help/index.html`) explains every parameter, model and result. In the repository:
[`docs/versions.md`](docs/versions.md) (what was implemented in every version, where and how it is tested, and what is planned),
[`docs/models.md`](docs/models.md) (the models, power profiles, computed heat transfer, which model to use),
[`docs/theory.md`](docs/theory.md) (every equation and approximation),
[`docs/validation.md`](docs/validation.md) (the same scenarios in every model, against a 3D solid, the old program and the solvers),
[`docs/calculators.md`](docs/calculators.md) (the Power Calculator) and the release notes [`CHANGELOG.md`](CHANGELOG.md). An example with power profiles from CSV files: [`examples/csv_profiles`](examples/csv_profiles).

## Versions

Semantic versioning; the version is defined in `pcbthermal/__init__.py` and shown in the title bar, status bar, About box and every report. Details of each version are in [`docs/versions.md`](docs/versions.md).

- **2.9.0** (2026-11-22): the finite-element model in time (animation, step responses, power profiles), the Difference view with a verdict from the comparison campaign of every model against the FEM (validation 56 and 57), copper slabs in the 3D solid, the surface read-out in the Analytic and the 3D solid, the exports named by read-out, Crank-Nicolson as the default stepping of the animation, three new warnings, the Models tab part by part, the user manual and the downloadable packages; two corrections that move numbers on purpose (the FEM source of a part on an outer layer, the interface pad of the 3D solid). Not in 2.9.0: the FEM on slanted or curved outlines and on imported copper, the measured memory law, the version comparison, the surface of a time simulation, the step aligned with a wave edge and the Portuguese manual (see `docs/versions.md` 'Planned').
- **2.8.0** (2026-11-16): the finite-element model (FEM, steady state only, its transient planned for 2.9.0; a comparison model off by default, pyamg optional), the surface read-out always shown beside the column mean, the grouped Simulation settings with one name per model (LPTN for the thermal network) and the unit rule (°C for temperatures, K for differences), the Summary table that names its read-outs, warning rows with a severity dot and the element label, File - Open recent; four model corrections that move numbers on purpose: the face film through the half copper layer (negligible on PCB copper, about 1 K on a 10 mm plate), drawn copper read as imported copper (FVM and FDM where an edge cuts a cell), the LPTN part rows and first link, the exact cover of a metal block. Board by board: [`releases/2.8.0/WHAT_MOVED.md`](releases/2.8.0/WHAT_MOVED.md).
- **2.7.1** (2026-11-13): a patch release: the Results page no longer scrolls sideways in a narrow window, the Properties focus and Duplicate fixes, a disclaimer line in every report, tests and documents; no result changes.
- **2.7.0** (2026-11-13): the GUI redesign (boxes, a collapsible Warnings list, layer keys), the cut overlay of the profile plots, the coldest-point marker, the edge film from the centroid for drawn and imported copper, the physical slabs of the simple stack-up, the harmonic FDM face and the FDM copper-edge faces, the ray rule of the via rim on imported copper, the Lumped lone via, the hole categories, edge warnings quoting an independent finite-element solution (`research/independent-fem-edge`), and the five small bug fixes; the frozen numbers refrozen once (details in [`CHANGELOG.md`](CHANGELOG.md)).
- **2.6.0** (2026-11-07): model corrections after the independent reviews (cut cells, laminate edge band, via barrel, Analytic per-layer edge, 3D solid slabs, face-down convection, fast square waves), the project package `.pcbtz`, a single Layer box, the Display views on the board; the frozen numbers refrozen once.
- **2.5.2** (2026-11-07): fixes: non-finite and absurd lengths refused on load and never written, the Pulsonix placement preamble, the licence header on every file, the re-import of a different board, theory text corrections (details in [`CHANGELOG.md`](CHANGELOG.md)).
- **2.5.1** (2026-11-06): the Display control and the map card, the Smooth and Terrain views and the underlay of the Results maps, copper drawn at 4096 pixels, the re-import of Gerber files, the checks of project files, the faster outline check, the memory estimate fix, warning texts by context and the toolbar icons; no model changes.
- **2.5.0** (2026-11-05): the Gerber import and the imported copper, parts from the paste layers with the exposed pad as the heat source, the memory guard, a faster direct solver for boards with many vias, the zonal Lumped model, the convective edge in the Analytic model, the mirror image of a board edge for vias, laminate options and more live warnings; the list with the numbers is in [`CHANGELOG.md`](CHANGELOG.md).
- **2.4.5** (2026-11-01): fixes only: vias converge with the cell in the FVM and FDM and are coupled in the SOR, the Lumped and Analytic models carry the constriction of the heat on a via, laminate nodes for patterned copper, a part across the board outline is weighted by its intersection, one factorisation for the top-path split, the SOR relaxation factor, and warnings of the limits of the models. Details in [`CHANGELOG.md`](CHANGELOG.md).
- **2.4.4** (2026-10-29): the Simulation footer stays in sight on a low window, a decimal comma pasted from the right-click menu is read as a point, and the warning for plate fins that are too close is now a check after the run on the channel Rayleigh number, with a text that follows the orientation of the board; no result changes.
- **2.4.3** (2026-10-29): corrections found by the investigations: a metal block is cut at the board outline, zones that meet inside a cell keep the copper of both, the top path exists only on a component, the 3D solid keeps the copper of a large via, the unknowns shown are the ones the models have, the via field is the drill diameter, plus an input warning for a source with component fields and small interface cleanups.
- **2.4.2** (2026-10-29): a reviewed interface (wider panels, Preferences as a list of sections, the decimal point everywhere, engineering notation for very small and very large numbers, a list of the input warnings), the Power Calculator with the uncertainty of the board description, an inner copper choice of 1 oz, corrections for one-layer boards, board outlines, the top path and finned blocks, measured run times and shorter documents.
- **2.4.1** (2026-10-22): the MIT licence stated the same way in LICENSE, README and the About box, and a note that results are not validated against a physical board; no change to the models.
- **2.4.0** (2026-10-22): parts with a junction temperature and a heatsink on the package, advanced stack-up with a cross-section view, any board outline, calculations that can be cancelled, the Power Calculator, a built-in user guide, tooltips and Preferences.
- **2.3.0** (2026-10-17): the finite-difference model also does animation and power profiles, metal blocks (heat spreaders) and the 3D solid model.
- **2.2.0** (2026-10-16): power tables from CSV files, a finite-difference model, a better analytic time response, a 3D check and a stress-tested application.
- **2.1.0** (2026-10-16): square-wave power profiles and heat transfer coefficients computed from the board temperature.
- **2.0.0** (2026-10-16): first release of the rebuilt program (the original wxPython program was 1.0.0, tag `legacy-wxpython-1.0.0`).

## Research

The investigations behind the models (what was simulated, compared and read, with figures) are in [`research/`](research/README.md), one folder per investigation; the scripts that reproduce the tables of `docs/validation.md` are there.

## Author and license

Pedro Silva, Silva Labs (contact: silva.pmm@gmail.com or the GitHub Issues page). Released under the MIT License (see `LICENSE`). The licence covers **everything that is ours** in this repository: the code (`pcbthermal/`, `examples/`, `tests/`), the documents (`README.md`, `CHANGELOG.md`, `docs/`, the user guide in `pcbthermal/help/`), the investigations (`research/`: documents, scripts and figures), the screenshots in `docs/images/` and the application icon in `ico/`. What is not ours keeps its owner's licence: the libraries below, the quoted sources (figures, catalogue numbers and short extracts are cited with their origin) and any downloaded board, which is never committed.

The results are a design aid and have not been validated against measurements of a physical board (see `docs/validation.md`); verify critical results by measurement. Third-party libraries are **not** part of this repository (they are installed from `requirements.txt` by `pip`) and keep their own licences. Read from the installed packages on 2026-10-23 (the exact text is in each package):

| Library | Used for | Licence |
| :-- | :-- | :-- |
| NumPy 2.5 | physics core | BSD-3-Clause (the wheel also carries 0BSD, MIT, Zlib and CC0 parts) |
| SciPy 1.18 | sparse solvers, physics | BSD-3-Clause |
| pyamg 5.4 | the multigrid preconditioner of the finite-element model on large meshes (**optional at run time**: the model is limited to small meshes without it) | MIT (the `License` field and the classifier of the metadata of the package installed from PyPI in a scratch folder outside the repository, 2026-11-15; it requires only NumPy and SciPy) |
| Matplotlib 3.11 | figures | Matplotlib licence (based on the Python Software Foundation licence, BSD-compatible) |
| PySide 6.12 / Qt 6.12 (Qt for Python) | the desktop application (bundled, unmodified, in the downloadable packages) | **LGPL-3.0** (the option used here; the wheels are offered under LGPL-3.0 **or** GPL-2.0 **or** GPL-3.0, and Qt also sells a commercial licence) |
| PyInstaller 6 (build tool only, `packaging/`; not a run-time dependency) | freezing the downloadable packages | GPL-2.0-or-later with the bootloader exception: the programs it builds may carry any licence |
| pytest, pytest-qt, pytest-timeout | tests only | MIT |
| reportlab 5.1 (`requirements-docs.txt`, documentation only: the PDF of the user manual, never imported by `pcbthermal`) | laying out the PDF of `docs/USER_MANUAL.md` (`tools/manual/`) | BSD (the `License` field and the classifier of the installed metadata, 2026-11-20: 'BSD license', 'OSI Approved :: BSD License'); it needs Pillow (brought by Matplotlib) and charset-normalizer (MIT) |
| **pypdfium2 5.15.2** (developer tool only: `tools/ocr/`, never imported by `pcbthermal`, not in `requirements.txt`) | rendering PDF pages and reading their text layer for the OCR tool | **BSD-3-Clause or Apache-2.0** (the `License` field of the metadata of the package installed from PyPI in a scratch virtual environment outside the repository reads `BSD-3-Clause, Apache-2.0, dependency licenses`, with the notices in `licenses/` of the wheel; checked on 2026-11-12, version 5.15.2); it bundles the Google PDFium library (Apache-2.0 / BSD-3-Clause) and permissive third-party libraries whose notices ship in the wheel; no Python dependency |

The Gerber reader adds **no dependency** (NumPy and SciPy only; the comparison tools of the Gerber research stay in `research/`). The developer tool `tools/ocr/` (not part of the program, never imported by `pcbthermal`) uses the standard library for its providers (Gemini, Anthropic and OpenRouter over HTTPS, key in the environment or `.ocr_keys`); its page rendering, text-layer, `assemble` and `map` commands import pypdfium2 (and Pillow, which Matplotlib already brings; Pillow 13.0.0 reads `MIT-CMU` in its metadata, the permissive HPND-style licence), which is not in `requirements.txt` and not installed in the project environments (the tool is run from the git-ignored `.venv-research`, `.venv-research/bin/python -m tools.ocr ...`). pypdfium2 is permissive (BSD-3-Clause or Apache-2.0) and is **installed with `pip` and imported, never copied or vendored into the repository**.

The MIT licence of this project and these licences are compatible: the code here only imports the libraries. The **downloadable packages** bundle Python, PySide 6 and Qt 6 (LGPL-3.0) and the other libraries, unmodified, in one folder (the Qt libraries are ordinary files you can replace). Each package carries the licence texts and notices in `licenses/` (the LGPL and GPL texts, the Qt third-party notices, the licence of every bundled library), `NOTICE.txt`, `SOURCE-OFFER.txt` and `REPLACING-QT.txt`; `SOURCE-OFFER.txt` says where the exact Qt and PySide source of the version is (the source tarballs, which the Qt Project also publishes, in one plain tar `PCB-Thermal-Lab-<version>-Qt-source.tar` attached to the release page of that version, and a written offer). Help - About names Qt and has a Licences button. You may replace the Qt libraries or run the program from source with your own Qt. The studies in `research/` may also use scikit-fem (BSD) as an offline cross-check; downloaded boards are never committed and keep their own licences.
