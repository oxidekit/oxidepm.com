"""Render one frame of a recording as a still SVG, for product panels on the site.

    python3 scripts/capture/still.py src/captures/rec/tui.cast --contains "Stop 'web'?" \
        --rows 13 --name tui-processes

picks the first frame whose text contains the given string, keeps its first --rows rows
and writes <name>-light.svg and <name>-dark.svg next to the cast. The frame is shown exactly
as recorded; only the rows below the cut are left out.
"""

import argparse
import json
from pathlib import Path

from render import PALETTES, frames, svg


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cast", type=Path)
    parser.add_argument("--contains", required=True, help="text the frame must contain")
    parser.add_argument("--rows", type=int, help="keep only the first N rows")
    parser.add_argument("--name", required=True, help="output name without theme and extension")
    args = parser.parse_args()

    with args.cast.open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
        snapshots = frames(header, (json.loads(line) for line in stream))
    for timestamp, snapshot in snapshots:
        text = "\n".join("".join(cell[0] for cell in row) for row in snapshot)
        if args.contains in text:
            break
    else:
        raise SystemExit(f"No frame of {args.cast} contains {args.contains!r}")
    if args.rows:
        snapshot = snapshot[: args.rows]
        header = dict(header, height=len(snapshot))
    for theme in PALETTES:
        target = args.cast.with_name(f"{args.name}-{theme}.svg")
        target.write_text(svg(header, [(timestamp, snapshot)], theme), encoding="utf-8")
        print(f"wrote {target} (frame at {timestamp:.2f}s)")


if __name__ == "__main__":
    main()
