#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file release_manual.py
@brief Make the Markdown user manual of a release: every relative picture link points at the tagged tree on raw.githubusercontent.com.
@details Usage: `python packaging/release_manual.py vX.Y.Z -o manual/PCB-Thermal-Lab-User-Manual.md [--manual docs/USER_MANUAL.md]`. The manual
         is attached to the release as a loose file, so its links `](images/NAME.png)` would break; each becomes
         `](https://raw.githubusercontent.com/<repo>/<tag>/docs/images/NAME.png)` (the tag pins the pictures). Everything else is copied byte for byte.
         Exit code 1 when a relative link is left, the number of links changed, or a named picture is missing from docs/images/.
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "silvapmm/pcb-thermal-lab"
RELATIVE = "](images/"                                    # The prefix of every picture link of docs/USER_MANUAL.md


def rewrite(text, tag, repo=REPO):
    """!
    @brief Replace every relative picture link by an absolute one that the tag pins.
    @param text Content of docs/USER_MANUAL.md.
    @param tag Release tag, for example "v2.10.0".
    @param repo GitHub "owner/name" of the repository.
    @return str The manual with absolute picture links.
    @throws ValueError If the link count changes or a relative link remains.
    """
    n = text.count(RELATIVE)
    out = text.replace(RELATIVE, f"](https://raw.githubusercontent.com/{repo}/{tag}/docs/images/")
    # The step fails rather than ship a manual with a broken picture
    if out.count("](https://raw.githubusercontent.com/") != n or RELATIVE in out:
        raise ValueError("the picture links were not all rewritten")
    return out


def image_names(text):
    """!
    @brief The picture files that the relative links of the manual name.
    @param text Content of docs/USER_MANUAL.md.
    @return list[str] File names after `images/`, in order of appearance.
    """
    return re.findall(re.escape(RELATIVE) + r"([^)\s]+)\)", text)


def main(argv=None):
    """!
    @brief Command line: write the manual of a release.
    @param argv Argument list (None: sys.argv).
    @return int 0 on success, 1 when a check fails.
    """
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tag", help="release tag, for example v2.10.0")
    ap.add_argument("-o", "--output", required=True, help="file to write")
    ap.add_argument("--manual", default=str(ROOT / "docs" / "USER_MANUAL.md"), help="the manual to read")
    ap.add_argument("--repo", default=REPO, help="GitHub owner/name")
    args = ap.parse_args(argv)
    src = Path(args.manual)
    text = src.read_bytes().decode("utf-8")               # bytes, so that line endings stay as they are
    missing = [n for n in image_names(text) if not (src.parent / "images" / n).is_file()]
    if missing:
        print(f"error: pictures missing from docs/images/: {missing}", file=sys.stderr)
        return 1
    try:
        out = rewrite(text, args.tag, args.repo)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_bytes(out.encode("utf-8"))
    print(f"{text.count(RELATIVE)} picture links point at {args.tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
