#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file check_release.py
@brief The check of the release job: the three packages carry the same Qt and PySide versions, and the Qt source tar attached to the release holds the source of those versions.
@details Usage: `python packaging/check_release.py FILES_DIR`. FILES_DIR holds what the build jobs kept: one `BUILD-RESULT-<system>.json` per package (a copy of the
         `BUILD-RESULT.json` of `build.py`), the archives and the plain tar `PCB-Thermal-Lab-<version>-Qt-source.tar` that the release job made from the Linux job's source
         (`qt_source_tar`; top folder `Qt-source/` with the five `*.tar.xz` and `QT-SOURCE-SHA256.txt`). Exit code 1, with the reasons printed, when a package is
         missing, when `qt` or `pyside` differ between the packages, when a package's own version differs from the others (or from `--version`, the tag without its v),
         when the tar is missing, is compressed, or lacks one of the source tarballs or its `QT-SOURCE-SHA256.txt`, when a source tarball is not named by those Qt and
         PySide versions, or when a sum in that file does not match its tarball inside the tar. It also opens every archive (`archive_problems`): the documents at the top of the package folder (`REQUIRED`) and the program
         must be there (and `PCB-Thermal-Lab-cli.exe` on Windows), no member may match `build.FORBIDDEN`, and `SOURCE-OFFER.txt` and `NOTICE.txt` must give the
         contacts of the written offer (no trial TODO text). This is the guard against a release whose packages and attached source disagree.
         Usage with the tag: `python packaging/check_release.py FILES_DIR --version 2.9.0`.
"""

import hashlib
import json
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402  (FORBIDDEN, SECOND_CONTACT and ISSUES_URL are defined once, in build.py; it imports only the standard library)

SYSTEMS = ("windows-x64", "linux-x64", "macos-arm64")
# What every package carries at the top of its folder (the LGPL material and the licences); the Windows package also has the console program
REQUIRED = ("LICENSE", "NOTICE.txt", "SOURCE-OFFER.txt", "REPLACING-QT.txt", "BUILD-INFO.txt", "licenses/INDEX.txt", "licenses/Qt/LGPL-3.0.txt",
            "licenses/Qt/GPL-3.0.txt", "licenses/Qt/THIRD-PARTY-NOTICES.txt", "licenses/Python/LICENSE.txt", "licenses/Python/INCORPORATED-SOFTWARE.rst")


def archive_problems(path, result):
    """!
    @brief Look inside one package archive: the documents at the top of its folder, the program, the contacts of the written offer, and no forbidden file.
    @param path The archive (.zip or .tar.gz).
    @param result Its BUILD-RESULT dict (folder, executable, os).
    @return list of str, the problems found.
    """
    name = Path(path).name
    if name.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            members = {i.filename: i for i in z.infolist() if not i.is_dir()}
            read = lambda m: z.read(m).decode("utf-8", "replace")          # noqa: E731
            texts = {m: read(m) for m in members if m.endswith(("SOURCE-OFFER.txt", "NOTICE.txt")) and m.count("/") == 1}
    else:
        with tarfile.open(path) as t:
            infos = [m for m in t.getmembers() if m.isfile() or m.issym()]
            members = {m.name: m for m in infos}
            texts = {m.name: t.extractfile(m).read().decode("utf-8", "replace") for m in infos
                     if m.isfile() and m.name.endswith(("SOURCE-OFFER.txt", "NOTICE.txt")) and m.name.count("/") == 1}
    folder = result.get("folder", "")
    problems = [f"{name}: {req} is missing" for req in REQUIRED + (result.get("executable", ""),) if f"{folder}/{req}" not in members]
    if result.get("os") == "windows" and f"{folder}/PCB-Thermal-Lab-cli.exe" not in members:
        problems.append(f"{name}: the console program PCB-Thermal-Lab-cli.exe is missing")
    bad = [m for m in members if build.FORBIDDEN.search(m) and "/licenses/" not in "/" + m]
    if bad:
        problems.append(f"{name}: files that must not be shipped: {', '.join(sorted(bad)[:5])}")
    offer = texts.get(f"{folder}/SOURCE-OFFER.txt", "")
    if offer and ("TODO" in offer or build.SECOND_CONTACT not in offer or build.ISSUES_URL not in offer):
        problems.append(f"{name}: SOURCE-OFFER.txt lacks a contact of the written offer (Issues page and {build.SECOND_CONTACT}) or still has the trial TODO text")
    notice = texts.get(f"{folder}/NOTICE.txt", "")
    if notice and build.SECOND_CONTACT not in notice:
        problems.append(f"{name}: NOTICE.txt does not give the contact {build.SECOND_CONTACT}")
    return problems


def qt_source_tar(version):
    """!
    @brief The name of the one tar that carries the Qt and PySide source on a release.
    @param version Version of the program without the v, for example "2.10.0".
    @return str File name, `PCB-Thermal-Lab-<version>-Qt-source.tar`.
    """
    return f"PCB-Thermal-Lab-{version}-Qt-source.tar"


def qt_tar_problems(path, names, qt, pyside):
    """!
    @brief Look inside the Qt source tar: top folder Qt-source/, every source tarball named by the Qt and PySide versions, the sums file, and each sum right.
    @param path The tar (plain, not compressed: the .tar.xz files inside are already compressed).
    @param names Names of the source tarballs the BUILD-RESULT lists (`source_assets`).
    @param qt Qt version of the packages.
    @param pyside PySide6 version of the packages.
    @return list of str, the problems found.
    """
    name = Path(path).name
    try:
        # "r:" refuses a compressed tar: the release carries the tar as is, without recompression
        t = tarfile.open(path, "r:")
    except (tarfile.TarError, OSError) as e:
        return [f"{name}: cannot be read as a plain tar ({e})"]
    with t:
        members = {m.name: m for m in t.getmembers() if m.isfile()}
        problems = [f"{name}: {m} is outside the folder Qt-source/" for m in members if not m.startswith("Qt-source/")]
        for wanted in list(names) + ["QT-SOURCE-SHA256.txt"]:
            if f"Qt-source/{wanted}" not in members:
                problems.append(f"{name}: Qt-source/{wanted} is missing")
        # The tarballs must be the source of the very versions in the packages: each name carries the Qt version (pyside-setup the PySide version)
        for n in names:
            wanted_version = pyside if n.startswith("pyside-setup") else qt
            if f"-src-{wanted_version}.tar" not in n:
                problems.append(f"the source tarball {n} is not the source of version {wanted_version} that the packages carry")
        if "Qt-source/QT-SOURCE-SHA256.txt" not in members:
            return problems
        listed = {}                                   # Lines "digest  file name", as qt_sources.fetch() writes them
        for line in t.extractfile(members["Qt-source/QT-SOURCE-SHA256.txt"]).read().decode("utf-8", "replace").splitlines():
            fields = line.split(None, 1)
            if len(fields) == 2:
                listed[fields[1].strip().lstrip("*")] = fields[0].lower()
            elif line.strip():
                problems.append(f"QT-SOURCE-SHA256.txt has a line that is not 'digest  name': {line.strip()[:60]}")
        for n in names:
            member = members.get(f"Qt-source/{n}")
            if n not in listed:
                problems.append(f"{n} is not in QT-SOURCE-SHA256.txt")
            elif member is not None:
                h = hashlib.sha256()
                f = t.extractfile(member)
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
                if h.hexdigest() != listed[n]:
                    problems.append(f"{n}: its SHA-256 differs from QT-SOURCE-SHA256.txt")
    return problems


def check(files, version=None):
    """!
    @brief Check the build results of a release.
    @param files Folder with the BUILD-RESULT-<system>.json files, the archives and the Qt source tar.
    @param version The version of the tag (without the v), or None to skip that comparison.
    @return list of str, the problems found (empty when the release is consistent).
    """
    files = Path(files)
    problems, results = [], {}
    for system in SYSTEMS:
        path = files / f"BUILD-RESULT-{system}.json"
        if not path.is_file():
            problems.append(f"missing {path.name}")
            continue
        results[system] = json.loads(path.read_text(encoding="utf-8"))
        if not (files / results[system]["archive"]).is_file():
            problems.append(f"{system}: the archive {results[system]['archive']} is not in {files}")
        else:
            problems += archive_problems(files / results[system]["archive"], results[system])
    for key in ("qt", "pyside", "version"):
        values = {s: r.get(key) for s, r in results.items()}
        if len(set(values.values())) > 1:
            problems.append(f"{key} differs between the packages: {values}")
    if results:
        any_result = next(iter(results.values()))
        if any_result.get("qt") not in (any_result.get("pyside"),):
            problems.append(f"Qt {any_result.get('qt')} and PySide6 {any_result.get('pyside')} are not the same version")
        for system, r in results.items():
            if r.get("source_assets") != any_result.get("source_assets"):
                problems.append(f"{system}: the list of source assets differs from the others")
        if version is not None and any_result.get("version") != version:
            problems.append(f"the packages are version {any_result.get('version')}, the tag says {version}")
        tar = files / qt_source_tar(version if version is not None else any_result.get("version"))
        if not tar.is_file():
            problems.append(f"{tar.name} is missing")
        else:
            problems += qt_tar_problems(tar, any_result.get("source_assets", []), any_result.get("qt"), any_result.get("pyside"))
    return problems


def main(argv=None):
    """!
    @brief Command line.
    @param argv Argument list (default sys.argv[1:]).
    @return int Exit code: 0 consistent, 1 problems.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    version = None
    if "--version" in args:
        i = args.index("--version")
        version = args[i + 1].lstrip("v") if i + 1 < len(args) else ""
        del args[i:i + 2]
    if len(args) != 1 or version == "":
        print("usage: check_release.py FILES_DIR [--version X.Y.Z]", file=sys.stderr)
        return 2
    problems = check(args[0], version)
    for p in problems:
        print("error:", p, file=sys.stderr)
    if not problems:
        print("the three packages and the attached Qt source agree")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
