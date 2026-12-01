#!/usr/bin/env python3
"""Check the site: the rules for generated screens, on the sources and on a built site.

    python3 scripts/check.py [BUILT_DIR]

BUILT_DIR defaults to the repository root, where the build writes the site. Exits 1 and
prints one message per problem, or prints "ok".
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screens  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main(argv):
    out = Path(argv[0]).resolve() if argv else ROOT
    problems = screens.verify(ROOT, out)
    for problem in problems:
        print("error: " + problem, file=sys.stderr)
    if not problems:
        print("ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
