#!/usr/bin/env python3
"""Check the site: the rules for generated screens, on the sources and on a built site.

    python3 scripts/check.py [BUILT_DIR]

BUILT_DIR defaults to the repository root, where the build writes the site. Exits 1 and
prints one message per problem, or prints "ok".
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import screens  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def install_commands(out):
    """Every built page that tells readers to install a version other than the release or the newest published pre-release."""
    allowed = {build.RELEASE_VERSION, build.PRERELEASE_VERSION}
    found = []
    for path in sorted(out.rglob("*")):
        if path.suffix not in (".html", ".md", ".txt") or not path.is_file() or ".git" in path.parts:
            continue
        for version in re.findall(r"update --version\s+(?:<[^>]*>)*v?([0-9][0-9A-Za-z.-]*)", path.read_text(encoding="utf-8", errors="replace")):
            if version not in allowed:
                found.append(f"{path.relative_to(out)}: 'update --version {version}' names a version that is neither {build.RELEASE_VERSION} nor {build.PRERELEASE_VERSION}")
    return found


def main(argv):
    out = Path(argv[0]).resolve() if argv else ROOT
    problems = screens.verify(ROOT, out) + install_commands(out)
    for problem in problems:
        print("error: " + problem, file=sys.stderr)
    if not problems:
        print("ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
