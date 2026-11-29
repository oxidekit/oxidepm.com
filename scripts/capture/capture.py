#!/usr/bin/env python3
"""Record the OxidePM demos in fresh Ubuntu containers."""

import argparse
import codecs
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import signal
import struct
import subprocess
from tempfile import TemporaryDirectory
import termios
import time
import tty
from uuid import uuid4

from render import CAPTION, SESSION_LINK, Screen, render_cast

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TARGET = Path(os.environ.get("CAPTURE_TARGET_DIR") or Path.home() / ".cache" / "oxidepm-capture-target")
BINARIES = ("oxidepm", "oxidepmd", "oxidepm-sandbox")
SESSIONS = {
    "hero": "OxidePM demo",
    "install-start": "Check the install and start the apps",
    "status": "Read the app status in a table and as JSON",
    "crash-restart": "Watch a worker back off and restart",
    "import-procfile": "Import a Procfile.dev",
    "hold-release": "Hold and release a worker",
    "agent-denied": "An agent's request is denied",
    "reap-list": "List recorded job survivors",
    "top": "OxidePM live process monitor",
    "tui": "OxidePM terminal dashboard",
    "tui-narrow": "OxidePM terminal dashboard on a narrow terminal",
}
TUI = {"tui", "tui-narrow"}
DASHBOARD_KEYS = (
    (("Processes", "web", "worker"), b"s"),
    (("Stop 'web'? y/n",), b"n"),
    (("Processes", "web"), b"l"),
    (("Logs - web", "Listening on"), b"q"),
)


def run(*command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def build(core, revision, online):
    TARGET.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(
        ["git", "-C", core, "rev-parse", "--verify", f"{revision}^{{commit}}"], text=True
    ).strip()
    with TemporaryDirectory(prefix="source-", dir=TARGET) as directory:
        archive = Path(directory) / "source.tar"
        run("git", "-C", core, "archive", "--output", archive, revision)
        run("tar", "-xf", archive, "-C", directory)
        archive.unlink()
        command = ["nice", "-n", "10", "cargo", "build", "--locked"]
        if not online:
            command.append("--offline")
        for package in BINARIES:
            command.extend(("-p", package))
        env = dict(os.environ, CARGO_BUILD_JOBS="8", CARGO_TARGET_DIR=str(TARGET),
                   CARGO_PROFILE_DEV_DEBUG="0")
        run(*command, cwd=directory, env=env)
    return TARGET / "debug", revision


def mount(source, destination, readonly=True):
    suffix = ",readonly" if readonly else ""
    return ["--mount", f"type=bind,src={source},dst={destination}{suffix}"]


def docker_command(name, image, binaries, bundle, output, session, width, height, owner):
    uid, gid = owner
    command = [
        "docker", "run", "--rm", "--init", "--name", name, "--interactive", "--tty",
        "--network", "none",
    ]
    command += mount(HERE, "/capture")
    command += mount(output, "/recordings", readonly=False)
    for binary in BINARIES:
        command += mount(binaries / binary, f"/input-{binary}")
    if session in TUI:
        command += mount(bundle, "/demo-bundle.tar.gz")
    command += [image, "sh", "/capture/session.sh", "setup", str(uid), str(gid),
                session, str(width), str(height)]
    return command


def record(command, cast, header, name):
    width, height = header["width"], header["height"]
    master, slave = pty.openpty()
    driver = Screen(width, height) if header.get("screen") == "alternate" else None
    keys = iter(DASHBOARD_KEYS) if driver else iter(())
    step = next(keys, None)
    matched_at = None
    decoder = codecs.getincrementaldecoder("utf-8")()
    recent = ""
    started = time.monotonic()
    deadline = started + (12 if driver else 90)
    try:
        tty.setraw(slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
        with subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave,
                              start_new_session=True) as process:
            os.close(slave)
            slave = None
            try:
                with cast.open("w", encoding="utf-8", buffering=1) as stream:
                    stream.write(json.dumps(header, ensure_ascii=False) + "\n")
                    while True:
                        if time.monotonic() > deadline:
                            waiting = f" Waiting for {step[0]}." if step else ""
                            last_screen = driver.text().rstrip() if driver else recent
                            raise RuntimeError(f"Session timed out.{waiting} Last output:\n{last_screen}")
                        if select.select([master], [], [], 0.05)[0]:
                            try:
                                data = os.read(master, 65536)
                            except OSError as error:
                                if error.errno != errno.EIO:  # The PTY signals EOF with EIO on Linux.
                                    raise
                                data = b""
                            if not data:
                                decoder.decode(b"", final=True)
                                break
                            output = decoder.decode(data)
                            if output:
                                elapsed = round(time.monotonic() - started, 6)
                                stream.write(json.dumps([elapsed, "o", output], ensure_ascii=False) + "\n")
                                recent = (recent + output)[-4000:]
                                if driver:
                                    driver.feed(output)
                        if step and driver.normal_screen is not None:
                            screen_text = driver.text()
                            if all(text in screen_text for text in step[0]):
                                matched_at = matched_at or time.monotonic()
                                if time.monotonic() - matched_at >= 0.7:
                                    os.write(master, step[1])
                                    elapsed = round(time.monotonic() - started, 6)
                                    stream.write(json.dumps([elapsed, "i", step[1].decode()]) + "\n")
                                    step = next(keys, None)
                                    deadline = time.monotonic() + 12
                                    matched_at = None
                            else:
                                matched_at = None
                result = process.wait(timeout=5)
                if result or step:
                    raise RuntimeError(f"Session exited with status {result}. Last output:\n{recent}")
            finally:
                if process.poll() is None:
                    try:
                        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=10)
                    finally:
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
    finally:
        if slave is not None:
            os.close(slave)
        os.close(master)


def trace_metadata(staging, header):
    observations = staging / "hero-observations.json"
    events = json.loads(observations.read_text())
    observations.unlink()
    trace = {
        "version": 1, "caption": header["caption"], "session_script": header["session_script"],
        "recording": "hero.cast", "events": events,
    }
    (staging / "hero-trace.json").write_text(json.dumps(trace, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, default=ROOT.parent / "oxidepm")
    parser.add_argument("--revision", help="Core Git revision to build, or provenance of the supplied binaries")
    parser.add_argument("--bin-dir", type=Path, help="Directory containing existing Linux core binaries")
    parser.add_argument("--online", action="store_true", help="Let Cargo download dependencies")
    parser.add_argument("--tui-bundle", type=Path, help="Local ui-tui adapter archive for this architecture")
    parser.add_argument("--out", type=Path, default=ROOT / "src/captures/rec")
    parser.add_argument("--session", action="append", choices=SESSIONS, help="Repeat to select sessions")
    args = parser.parse_args()
    sessions = args.session or [name for name in SESSIONS if args.tui_bundle or name not in TUI]
    if TUI.intersection(sessions) and not args.tui_bundle:
        parser.error("TUI sessions require --tui-bundle")
    bundle = args.tui_bundle.resolve(strict=True) if args.tui_bundle else None
    if args.bin_dir:
        binaries, revision = args.bin_dir.resolve(strict=True), args.revision
    else:
        binaries, revision = build(args.core.resolve(strict=True), args.revision or "HEAD", args.online)
    for binary in BINARIES:
        if not (binaries / binary).is_file() or not os.access(binaries / binary, os.X_OK):
            parser.error(f"missing executable {binaries / binary}")
    args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".capture-", dir=args.out) as directory:
        staging = Path(directory).resolve()
        owner = (os.getuid(), os.getgid())
        if owner[0] == 0:
            owner = (1000, 1000)
            os.chown(staging, *owner)
        tag = f"oxidepm-capture:{uuid4().hex}"
        with (HERE / "Dockerfile").open("rb") as dockerfile:
            run("docker", "build", "-t", tag, "-", stdin=dockerfile)
        try:
            for session in dict.fromkeys(sessions):
                width, height = (64, 22) if session == "tui-narrow" else (104, 36)
                header = {
                    "version": 2, "width": width, "height": height, "timestamp": int(time.time()),
                    "title": SESSIONS[session], "env": {"TERM": "xterm-256color", "SHELL": "/bin/sh"},
                    "caption": CAPTION, "session_script": SESSION_LINK,
                }
                if revision:
                    header["core_revision"] = revision
                if session in TUI:
                    header["screen"] = "alternate"
                name = f"oxidepm-capture-{uuid4().hex}"
                cast = staging / f"{session}.cast"
                print(f"Recording {session}", flush=True)
                command = docker_command(name, tag, binaries, bundle, staging, session, width, height, owner)
                record(command, cast, header, name)
                render_cast(cast)
                if session == "hero":
                    trace_metadata(staging, header)
                for asset in sorted(staging.iterdir()):
                    asset.replace(args.out / asset.name)
        finally:
            run("docker", "image", "rm", tag, stdout=subprocess.DEVNULL)


def terminate(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    main()
