# PCB Thermal Lab

<img src="ico/png/pcb-board_128.png" alt="PCB Thermal Lab icon" width="96" align="right">

[![Version](https://img.shields.io/badge/version-2.9.0-4f46e5)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-4614%20passed-2da44e)](tests)
![Python](https://img.shields.io/badge/python-3.13-3776ab)
[![Licence](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
![Platforms](https://img.shields.io/badge/platforms-macOS%20(tested)%20%7C%20Windows%20%7C%20Linux%20(CI%20self--test)-555)

PCB Thermal Lab works out how hot a printed circuit board gets. You draw the board (or import its Gerber files), give each part the power it dissipates, and the program computes the temperature of every copper layer, the hot spots, the junction temperature of each part and how the board heats up in time.

It is for electronics designers who want to check a layout before it is built, and for anyone who wants to see where the heat of a board goes. It is a design aid: **no model has been compared with a measurement of a physical board yet** (see [`docs/validation.md`](docs/validation.md)), so verify critical designs by measurement.

Platforms: the whole test battery runs on macOS only. The Windows and Linux evidence is the self-test of the release workflow (an offscreen start of each package that opens the main window and solves a board, `packaging/README.md`); no person has used the program on Windows or Linux.

![Editor](docs/images/editor.png)

## Download

Ready-to-run packages are on the [Releases page](https://github.com/silvapmm/pcb-thermal-lab/releases/latest). Unzip and run; nothing is installed and Python is not needed. Direct links of version 2.9.0:

| System | Package (2.9.0) | Requirement | First start |
| :-- | :-- | :-- | :-- |
| Windows x64 | [`PCB-Thermal-Lab-2.9.0-windows-x64.zip`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-2.9.0-windows-x64.zip) | Windows 10 or 11 (64-bit) | SmartScreen, see below |
| Linux x64 | [`PCB-Thermal-Lab-2.9.0-linux-x64.tar.gz`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-2.9.0-linux-x64.tar.gz) | glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+, Fedora 36+) | system libraries, see below |
| macOS Apple silicon | [`PCB-Thermal-Lab-2.9.0-macos-arm64.zip`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-2.9.0-macos-arm64.zip) | macOS 14 or newer, Apple silicon only | Gatekeeper, **Open Anyway** (below) |

The release page also has [`SHA256SUMS.txt`](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/SHA256SUMS.txt) (the checksum of every package), the exact Qt and PySide source in one tar, `PCB-Thermal-Lab-<version>-Qt-source.tar` (the packages use Qt under the LGPL-3.0), and the user manual as a PDF, [PCB-Thermal-Lab-User-Manual.pdf](https://github.com/silvapmm/pcb-thermal-lab/releases/download/v2.9.0/PCB-Thermal-Lab-User-Manual.pdf).

**First run.** The packages are **not signed**, so the first start asks for a confirmation:

- **Windows**: SmartScreen says "Windows protected your PC": More info, Run anyway.
- **macOS** (14 or newer: the PySide6 6.12 wheel is built for macOS 14): Gatekeeper blocks the first start. Click Done, then open System Settings, Privacy & Security, and under Security click **Open Anyway** for PCB Thermal Lab (since macOS 15 the old right click, Open no longer bypasses Gatekeeper). Or, in a terminal, once: `xattr -dr com.apple.quarantine "PCB Thermal Lab.app"`.
- **Linux**: needs glibc 2.35 or newer; older distributions (Ubuntu 20.04, Debian 11, RHEL/Rocky 8-9) are not supported by this package: run from source with pip instead. `tar xzf` and run `PCB-Thermal-Lab`; a normal desktop has the system libraries it needs (the list, if it does not start: user manual, section 2.2).

`PCB-Thermal-Lab --selftest` (on Windows the `-cli` program prints it) checks a package. Replacing the Qt libraries (`REPLACING-QT.txt`): the swap was checked on macOS only; it was not tried on Windows or Linux. Installation step by step: [user manual, chapter 2](docs/USER_MANUAL.md#2-installation). How the packages are built and what each one carries: [`packaging/README.md`](packaging/README.md).

## Run from source

Python 3.13:

```sh
git clone https://github.com/silvapmm/pcb-thermal-lab.git
cd pcb-thermal-lab
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt     # numpy, scipy, matplotlib, PySide6, pyamg, pytest

.venv/bin/python -m pcbthermal gui                                        # the application
.venv/bin/python -m pcbthermal run examples/example_board.pcbt.json       # command line: the main models, a report and plots
.venv/bin/python -m pcbthermal transient examples/example_board.pcbt.json --gif   # the heat-up as an animation
.venv/bin/python -m pcbthermal --version
.venv/bin/python -m pytest -q tests                                       # the tests
```

Every command and option, and the Python API for scripts and parameter sweeps: [user manual, chapter 11](docs/USER_MANUAL.md#11-command-line-reference).

## What it does

- **Six models of the same board.** The finite-volume model (FVM) is the reference; the thermal network (LPTN) and the analytical Fourier series (Analytic) are fast estimates. Three more models, off by default, cross-check them: finite differences (FDM), a 3D solid and finite elements (FEM). Each reports its energy balance.
- **The board.** A simple or an advanced stack-up (a thickness per copper layer, a thickness and a material per dielectric, typical stack-ups of 1 to 12 layers), any board outline, copper zones, plated vias, heatsinks and metal blocks, and heat transfer to the air typed in or computed (natural or forced convection plus radiation).
- **The parts.** A heat source on its footprint with a junction-to-pad resistance from its datasheet, giving the junction temperature and its margin; a heatsink on the package; a power that is constant, a square wave or a table from a CSV file.
- **Inputs.** Draw the board in the editor (rectangles, polygons, a background photo, undo and redo) or import it from Gerber, Excellon and placement files with the program's own reader, which turns the paste layers into parts and the plated holes into vias.
- **Outputs.** Temperature maps of every layer and of the outer faces, gradients, profiles along a cut, the hot and the coldest point, a table of the parts, every model side by side and the difference between two models, the heat-up in time as an animation (GIF export), a report, CSV files and figures. Projects are plain JSON (`.pcbt.json`) or a package (`.pcbtz`).
- **Tools.** The Power Calculator (the power of a part from a temperature measured on the board), live input warnings, a memory estimate before every run, calculations that run in a separate process and can be cancelled, and a command line.

### Which model should I use?

| Model | What it is | Use it for |
| :-- | :-- | :-- |
| **FVM** (finite volumes) | the reference: any geometry, the full field, time and animation | the numbers you sign off |
| **LPTN** (thermal network) | the fastest (about 10 ms on the example board) | exploring a design, parameter sweeps, ranking layouts |
| **Analytic** (cosine series) | exact on uniform boards, independent of the FVM | quick estimates with solid copper planes |
| **FDM** (finite differences) | the same equations on grid points | checking the FVM |
| **3D solid** | every copper layer and gap as a real slab; steady state only | checking the layered models on your own board |
| **FEM** (finite elements) | several elements through thick copper, hollow vias; steady and in time | thick plates and blocks, the first seconds after a power step |

Rule of thumb: run them all (`--model compare`); if they agree within about 5 % and there are no warnings the numbers are consistent; if not, trust the FVM. The error and the run time of each model: [`docs/models.md` 2.5](docs/models.md#25-which-model-for-which-job).

## Screenshots

All screenshots are in the light theme (the dark theme is one View menu item away). The screenshots of an imported board show the RP2040 minimal design (Raspberry Pi, BSD-3-Clause), imported from its Gerber files and drawn by `examples/make_screenshots.py --import <folder>`.

| | |
| :-- | :-- |
| ![Gerber import, step 2: parts from the paste layer, the RP2040 chip with its exposed pad as the heat source](docs/images/import_step2.png)<br>*Gerber import, step 2: parts from the paste layer, the RP2040 chip with its exposed pad as the heat source* | ![The imported RP2040 board in the editor, with the copper drawn and the live Warnings (7) box of the Simulation settings, one closed row per warning with a severity dot and the label of its element at the end, and the first one opened](docs/images/editor_warnings.png)<br>*The imported board in the editor with the live Warnings box* |
| ![The imported board in the editor (light theme)](docs/images/editor_imported.png)<br>*The imported board in the editor* | ![Temperature of the imported board (FVM)](docs/images/results_temperature_imported.png)<br>*Temperature of the imported board (FVM)* |
| ![Stack-up](docs/images/stackup.png)<br>*Stack-up* | ![Stack-up with the inner copper set to 1 oz](docs/images/stackup_inner_copper.png)<br>*Stack-up with the inner copper set to 1 oz* |
| ![Power Calculator with the board description and the terms of the band](docs/images/calculator_design.png)<br>*Power Calculator* | ![Environment panel: computed heat transfer, vertical board and its natural convection form](docs/images/environment_natural_form.png)<br>*Environment panel: computed heat transfer* |
| ![Board outline drawn in the editor](docs/images/outline.png)<br>*Board outline drawn in the editor* | ![Board outline](docs/images/outline_temperature.png)<br>*Temperature of a board with an outline* |
| ![Temperature](docs/images/results_temperature.png)<br>*Temperature* | ![Difference view: the LPTN minus the FVM on the example board, the verdict line under the controls](docs/images/results_difference.png)<br>*Difference view: the LPTN minus the FVM* |
| ![Components tab: the statistics of every part, with a line that names the reference model](docs/images/results_components.png)<br>*Components tab* | ![Models tab: the temperature under every part in the six models, the reference first, and the whole board in every model](docs/images/results_models.png)<br>*Models tab: every part in the six models* |
| ![Animation tab: the heat-up of the example board, frame at 55 % of the run](docs/images/animation.png)<br>*Animation tab: the heat-up of the example board* | ![Temperature tab with Layer All (2 x 2), View Smooth and Underlay Copper on the 4-layer example board](docs/images/results_views.png)<br>*All layers, View Smooth, Underlay Copper* |
| ![Temperature tab, View Terrain with contour lines every 5 K](docs/images/results_terrain.png)<br>*View Terrain with contour lines every 5 K* | ![Profiles tab: temperature along a cut with the cut overlay, the board picture and the map with the cut line](docs/images/results_profile_cut.png)<br>*Profiles tab: temperature along a cut* |
| ![Animation tab with View Smooth and Underlay Copper](docs/images/animation_underlay.png)<br>*Animation with View Smooth and Underlay Copper* | ![The map on the board: the card with the model, max and min, the two rings and the colour bar](docs/images/editor_overlay.png)<br>*The map on the board* |
| ![The Display popover opened from the Board tab](docs/images/display_popover.png)<br>*The Display popover* | ![A hand-drawn board over a background image (a generated test sketch)](docs/images/editor_background.png)<br>*A hand-drawn board over a background image* |
| ![Summary](docs/images/results_summary.png)<br>*Summary* | ![Summary of an imported board, with its notes and warnings](docs/images/results_summary_imported.png)<br>*Summary of an imported board, with its notes and warnings* |
| ![Power profile](docs/images/power_profile.png)<br>*Power profile* | ![Time simulation](docs/images/results_power_profile.png)<br>*Time simulation* |

## Help us test your CAD tool

The Gerber reader recognises the program that wrote the files from their headers. It was tested on files from KiCad, Altium, EAGLE, Allegro, Xpedition and several others (the list, with the number of sample sets of each, is in [`docs/models.md` 19.3](docs/models.md#193-cad-profiles-which-program-wrote-the-files)). Not tested: Zuken CR-8000 and CR-5000, CADSTAR, PADS Professional, Allegro X, OrCAD X, a recent Xpedition, EasyEDA Pro, Horizon. If you use one of them or a version we have not seen, a sample helps more than anything else.

* **What to send**: one complete fabrication output (Gerber, drill and placement files, and the output settings if you can) of a board you are free to share, such as a demonstration or open-hardware board. If you cannot share a board, the first 30 lines of one copper Gerber and one drill file are already useful. Remove or replace anything private first (file headers may hold a user name, a computer name or a folder path).
* **How**: open an issue on the project's GitHub page and attach the files, or say there how you would rather send them. The program never uploads anything: no file leaves your computer unless you send it.
* **What we do with it**: we only read which program wrote the files and how it writes them (the header lines, the units and formats, the names of the layers) and check that the reader understands them. We do not commit your files to the repository or publish them; we keep only the counts and the conventions we learned, and we credit you if you wish. Tell us the licence under which we may keep the files for testing.

## Documentation

| | |
| :-- | :-- |
| **User manual** | [`docs/USER_MANUAL.md`](docs/USER_MANUAL.md): installation, a tour of the window, tutorials, every setting, the results, the command line, troubleshooting. As a PDF: [latest release](https://github.com/silvapmm/pcb-thermal-lab/releases/latest/download/PCB-Thermal-Lab-User-Manual.pdf) (attached to each release from 2.9.0 on; build it yourself with `.venv/bin/python -m tools.manual.build_manual_pdf` after `pip install -r requirements-docs.txt`) |
| **In the program** | **Help - User guide** (`F1`), the same text as [`pcbthermal/help/index.html`](pcbthermal/help/index.html) |
| **The models** | [`docs/models.md`](docs/models.md): what each model is, which one to use, power profiles, heat transfer, the Gerber reader |
| **The physics** | [`docs/theory.md`](docs/theory.md): every equation and approximation, with its sources |
| **How far to trust it** | [`docs/validation.md`](docs/validation.md): the same scenarios in every model, against independent solutions |
| **The Power Calculator** | [`docs/calculators.md`](docs/calculators.md): its formulas and its checks against datasheets |
| **What changed** | [`CHANGELOG.md`](CHANGELOG.md) (release notes) and [`docs/versions.md`](docs/versions.md) (every version, how it was tested, what is planned) |
| **Examples** | [`examples/`](examples) (example boards; power profiles from CSV files in [`examples/csv_profiles`](examples/csv_profiles)) |
| **Research** | [`research/`](research/README.md): the investigations behind the models, one folder each, with the scripts that reproduce the tables of `docs/validation.md` |
| **Questions, bugs, files from your CAD tool** | [Issues](https://github.com/silvapmm/pcb-thermal-lab/issues) |

## Versions

Semantic versioning; the version is defined in `pcbthermal/__init__.py` and shown in the title bar, status bar, About box and every report. The current release:

- **2.9.0** (2026-11-22): the finite-element model in time (animation, step responses, power profiles), the Difference view, copper slabs in the 3D solid, the surface read-out in the Analytic and the 3D solid, Crank-Nicolson as the default stepping of the animation, the user manual and the downloadable packages.

Every earlier version, what changed and how it was tested: [`docs/versions.md`](docs/versions.md) and [`CHANGELOG.md`](CHANGELOG.md).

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
