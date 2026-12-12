#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file release_notes.py
@brief The short text of a release (`gh release create --notes-file`) and the check that the CHANGELOG has the entry of the version.
@details Usage: `python packaging/release_notes.py 2.10.0 [-o notes.md] [--changelog CHANGELOG.md] [--build-result BUILD-RESULT.json --sums SHA256SUMS.txt] [--repo OWNER/NAME]`.
         Maintainer's decision of 2026-12-01: the text is short, like the one of the Stator Winder repository; the CHANGELOG section is NOT pasted (what changed lives in
         CHANGELOG.md and docs/versions.md, linked at the tag). The text is: one fixed sentence (links pinned to the tag), `## First run` (confirmations, glibc, the table of
         SHA-256 of the three packages and of the Qt tar) and `## Qt and PySide source` (LGPL, the tar, SOURCE-OFFER, REPLACING-QT.txt). The last two parts need
         `--build-result` (and the table `--sums`). The version must have its `## [X.Y.Z]` section in the CHANGELOG (`extract`; a pre-release such as 2.9.0rc1 may use
         `## [Unreleased]`): exit code 1 when it has none, so that a release without its CHANGELOG entry stops the workflow.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "silvapmm/pcb-thermal-lab"                         # Default repository of the pinned links
WORDS = {3: "three", 4: "four", 5: "five", 6: "six", 7: "seven"}
PRERELEASE = re.compile(r"[0-9](a|b|rc)[0-9]+$")          # A pre-release version such as 2.9.0rc1 (tag v2.9.0rc1)


def extract(text, version):
    """!
    @brief The notes of one version.
    @param text Content of CHANGELOG.md.
    @param version Version without a leading "v", for example "2.8.0".
    @return str The section without its heading, stripped; "" when the version is not in the file.
    """
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.match(r"##\s*\[" + re.escape(version) + r"\]", ln)), None)
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## [")), len(lines))
    return "\n".join(lines[start + 1:end]).strip() + "\n"


def intro_section(version, repo=REPO):
    """!
    @brief The fixed first paragraph of a release: what it is, what is attached, where the changes and the tests are written (links pinned to the tag).
    @param version Version of the program without the v, for example "2.10.0".
    @param repo GitHub repository, "owner/name".
    @return str Markdown, ending with a newline.
    """
    base = f"https://github.com/{repo}/blob/v{version}"
    return (f"**PCB Thermal Lab {version}**: thermal simulation of printed circuit boards. Packages for Windows x64, Linux x64 and macOS arm64, the user manual "
            f"(PDF and Markdown) and the Qt source are attached. What changed in this version and how it was tested: [`CHANGELOG.md`]({base}/CHANGELOG.md) and "
            f"[`docs/versions.md`]({base}/docs/versions.md) in the tagged source.\n")


def source_section(qt, pyside, assets, version):
    """!
    @brief The section every release's text carries about the Qt and PySide source attached to it (LGPL-3.0): one plain tar that holds the tarballs.
    @param qt Qt version.
    @param pyside PySide6 version.
    @param assets Names of the source tarballs inside the tar.
    @param version Version of the program without the v, for example "2.10.0" (names the tar).
    @return str Markdown, ending with a newline.
    """
    tar = f"PCB-Thermal-Lab-{version}-Qt-source.tar"
    count = WORDS.get(len(assets), str(len(assets)))
    return (f"\n## Qt and PySide source\n\nThe packages include Qt {qt} and PySide6 {pyside} under the LGPL-3.0, unmodified. Their exact source is attached as `{tar}` "
            f"(a plain tar; its folder `Qt-source/` holds the {count} source tarballs and `QT-SOURCE-SHA256.txt`). Where `SOURCE-OFFER.txt` in a package names them as "
            "separate files, they are the files inside this tar. How to replace Qt with your own build: `REPLACING-QT.txt` in the package.\n")


def package_sums(sums_text):
    """!
    @brief The SHA-256 lines of the release files in a SHA256SUMS.txt: the packages in name order, then the Qt source tar (the loose tarballs are left out).
    @param sums_text Content of SHA256SUMS.txt (`<64 hex digits>  <file name>` per line).
    @return list of (str, str): (file name, SHA-256).
    """
    out = []
    for line in sums_text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(PCB-Thermal-Lab-\S+)", line.strip())
        if m:
            out.append((m.group(2), m.group(1).lower()))
    # The tar goes last, after the three packages
    return sorted(out, key=lambda item: (item[0].endswith("-Qt-source.tar"), item[0]))


def first_run_section(sums):
    """!
    @brief The "First run" section: how to open the unsigned packages, the Linux requirement and the table of checksums.
    @param sums List of (file name, SHA-256) as package_sums returns it.
    @return str Markdown, ending with a newline.
    """
    rows = "\n".join(f"| `{name}` | `{digest}` |" for name, digest in sums)
    return (
        "\n## First run\n\n"
        "The packages are **not signed**, so the first start asks for a confirmation. Unpack the whole archive first; nothing is installed and Python is not needed.\n\n"
        "- **macOS** (macOS 14 or newer, Apple silicon): open the app once and click Done on the warning; then System Settings, Privacy & Security, Security, "
        "**Open Anyway** for PCB Thermal Lab, confirm and authenticate with your password or Touch ID.\n"
        "- **Windows**: SmartScreen says \"Windows protected your PC\": More info, **Run anyway**.\n"
        "- **Linux**: built on Ubuntu 22.04, it needs glibc 2.35 or newer (Ubuntu 22.04 and later, Debian 12 and later, Fedora 36 and later). Older systems "
        "(Ubuntu 20.04, Debian 11, RHEL and Rocky 8 and 9) are not supported by this package: run from source with pip instead.\n\n"
        f"Packages (SHA-256; `sha256sum -c SHA256SUMS.txt` checks them):\n\n| File | SHA-256 |\n| :-- | :-- |\n{rows}\n")


def main(argv=None):
    """!
    @brief Command line.
    @param argv Argument list (default sys.argv[1:]).
    @return Exit code: 0 written, 1 version not found.
    """
    ap = argparse.ArgumentParser(description=__doc__.split("@details")[0].replace("@file release_notes.py", "").strip())
    ap.add_argument("version", help="version without the leading v, for example 2.8.0")
    ap.add_argument("-o", "--output", help="file to write (default: standard output)")
    ap.add_argument("--build-result", help="a BUILD-RESULT*.json of the release: append the paragraph that names the attached Qt and PySide source tar")
    ap.add_argument("--sums", help="the SHA256SUMS.txt of the release (with --build-result): append the 'First run' section with the checksums of the packages")
    ap.add_argument("--repo", default=REPO, help="GitHub repository of the pinned links, owner/name")
    ap.add_argument("--changelog", default=str(ROOT / "CHANGELOG.md"), help="CHANGELOG.md to read")
    args = ap.parse_args(argv)
    text = Path(args.changelog).read_text(encoding="utf-8")
    version = args.version.lstrip("v")
    entry = extract(text, version)
    if not entry.strip() and PRERELEASE.search(version):
        # A pre-release (2.9.0rc1) has no section of its own: the Unreleased section stands for it
        entry = extract(text, "Unreleased")
    if not entry.strip():
        print(f"error: no section '## [{args.version}]' in {args.changelog}", file=sys.stderr)
        return 1
    # The CHANGELOG entry is only checked: its text is not pasted (the release text is short, maintainer's decision of 2026-12-01)
    notes = intro_section(version, args.repo)
    if args.build_result:
        info = json.loads(Path(args.build_result).read_text(encoding="utf-8"))
        if args.sums:
            sums = package_sums(Path(args.sums).read_text(encoding="utf-8"))
            if not sums:
                print(f"error: no package checksum in {args.sums}", file=sys.stderr)
                return 1
            notes += first_run_section(sums)
        notes += source_section(info["qt"], info["pyside"], info["source_assets"], version)
    if args.output:
        Path(args.output).write_text(notes, encoding="utf-8")
    else:
        sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
