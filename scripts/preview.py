#!/usr/bin/env python3
"""Build, check and serve a dedicated preview directory on loopback."""

import argparse
import hashlib
import http.server
import os
import signal
import subprocess
import sys
from functools import partial
from pathlib import Path

from build import ROOT

MARKER = ".oxidepm-preview"
CHECKOUT = hashlib.sha256(os.fsencode(ROOT)).hexdigest() + "\n"


def output_path(requested):
    path = Path(os.path.abspath(requested.expanduser()))
    out = path.resolve()
    if out == ROOT or out.is_relative_to(ROOT) or ROOT.is_relative_to(out):
        raise ValueError("preview output must be outside the site checkout")
    if path != out:
        raise ValueError("preview output must use a path without symbolic links")
    if any((parent / ".git").exists() for parent in (out, *out.parents)):
        raise ValueError("preview output must be outside Git checkouts")
    if not out.exists():
        return out
    if not out.is_dir():
        raise ValueError("preview output must be a dedicated preview directory")
    entries = list(out.iterdir())
    marker = out / MARKER
    if entries and (marker.is_symlink() or not marker.is_file()
                    or marker.read_text(encoding="utf-8") != CHECKOUT):
        raise ValueError("preview output must be an empty or dedicated preview directory")
    for entry in out.rglob("*"):
        if entry.is_symlink() or (not entry.is_dir()
                                  and (not entry.is_file() or entry.stat().st_nlink != 1)):
            raise ValueError(f"preview output contains an unsafe entry: {entry}")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int, default=8937, nargs="?")
    parser.add_argument("--out", type=Path, default=os.getenv(
        "PREVIEW_DIR", Path.home() / ".cache" / "oxidepm" / "site-preview"))
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        out = output_path(args.out)
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
    address = ("127.0.0.1", args.port)
    try:
        server = http.server.ThreadingHTTPServer(address, handler)
    except OSError as error:
        parser.error(f"cannot bind {address[0]}:{address[1]}: {error}")
    with server:
        out.mkdir(parents=True, exist_ok=True)
        (out / MARKER).write_text(CHECKOUT, encoding="utf-8")
        for script, flags in (("build.py", ["--out"]), ("check.py", [])):
            result = subprocess.run([sys.executable, ROOT / "scripts" / script, *flags, out])
            if result.returncode:
                return result.returncode
        print(f"Preview at http://{address[0]}:{address[1]}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
