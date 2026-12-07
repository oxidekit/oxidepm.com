#!/usr/bin/env python3
"""Record the OxidePM demos and screens in fresh Ubuntu containers."""

import argparse
import codecs
from datetime import datetime, timezone
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import termios
import time
import tty
from uuid import uuid4

from render import CAPTION, SESSION_LINK, Screen, frames, render_cast, transcript_text, trim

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
    "docs-captures": "Docs and security text captures",
}
DOCS_CAPTURES = "docs-captures"
# Screens are single terminal views for the site. Each one is recorded by the session
# "screen-<id>" and described here: terminal size, the commands it shows, the first
# release with its content or look, and which frame is the screen.
SCREENS = {
    "status-table": dict(title="The status table after a worker recovered", cols=80, rows=24,
                         shown=["oxidepm status"], since="0.5.0", frame="last"),
    "status-backoff": dict(title="The status table while a worker is in backoff", cols=80, rows=24,
                           shown=["oxidepm status"], since="0.5.0", frame="last"),
    "crash-log": dict(title="The log of a worker that crashed and restarted", cols=80, rows=24,
                      shown=["oxidepm logs worker --lines 6"], since="0.4.0", frame="last"),
    "denied-protected": dict(title="An agent's stop of a protected app is denied", cols=68, rows=30,
                             shown=["oxidepm stop web", "oxidepm audit --security --actor ai:demo-agent --op stop"],
                             since="0.4.0", frame="last"),
    "approval-pending": dict(title="An approval request waiting for a person", cols=80, rows=24,
                             shown=["oxidepm approvals show <id>"], since="0.5.0", frame="last"),
    "approval-decided": dict(title="A person approves a request at the terminal", cols=80, rows=34,
                             shown=["oxidepm approvals approve <id>", "oxidepm approvals show <id>"],
                             since="0.5.0", frame="last"),
    "hold-status": dict(title="A worker on hold", cols=80, rows=24,
                        shown=["oxidepm hold worker --reason maintenance", "oxidepm status"],
                        since="0.5.0", frame="last"),
    "tui-processes": dict(title="The terminal dashboard asking before it stops an app", cols=104, rows=12,
                          shown=["oxidepm monit"], since="0.5.0", frame={"contains": "Stop 'web'?"},
                          tag="ui-tui adapter"),
    "tui-narrow": dict(title="The terminal dashboard on a narrow terminal", cols=64, rows=22,
                       shown=["oxidepm monit"], since="0.5.0", frame={"contains": "Stop 'web'?"},
                       tag="ui-tui adapter"),
}
# The demo recordings are described in the manifest too. Every one shows the output of the
# binaries it was recorded with, which is the look of the next release.
RECORDING_SINCE = "0.5.0"
SCREEN_PREFIX = "screen-"
for _id, _screen in SCREENS.items():
    SESSIONS[SCREEN_PREFIX + _id] = _screen["title"]
TUI = {"tui", "tui-narrow", "screen-tui-processes", "screen-tui-narrow"}
SESSION_SCRIPT = "scripts/capture/session.sh"
COMMIT = re.compile(r"[0-9a-f]{40}")
DASHBOARD_KEYS = (
    (("Processes", "web", "worker"), b"s"),
    (("Stop 'web'? y/n",), b"n"),
    (("Processes", "web"), b"l"),
    (("Logs - web", "Listening on"), b"q"),
)
NO_IMAGE = ("base image missing: run python3 scripts/capture/capture.py --prepare-image "
            "(needs network once)")


def run(*command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def terminal_size(session):
    screen = SCREENS.get(session.removeprefix(SCREEN_PREFIX)) if session.startswith(SCREEN_PREFIX) else None
    if screen:
        return screen["cols"], screen["rows"]
    return (64, 22) if session == "tui-narrow" else (104, 36)


def image_tag():
    """The base image is named after the Dockerfile so a changed Dockerfile needs a new image."""
    digest = hashlib.sha256((HERE / "Dockerfile").read_bytes()).hexdigest()
    return f"oxidepm-capture-base:{digest[:8]}"


def image_id(tag):
    result = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", tag],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def prepare_image():
    tag = image_tag()
    with (HERE / "Dockerfile").open("rb") as dockerfile:
        run("docker", "build", "-t", tag, "-", stdin=dockerfile)
    print(f"Prepared {tag}", flush=True)


def docker_run(name, labels):
    command = ["docker", "run", "--rm"]
    if name:
        command += ["--name", name]
    for label in labels:
        command += ["--label", label]
    return command


def image_python(tag, name=None, labels=()):
    command = docker_run(name, labels) + ["--network", "none", tag, "python3", "--version"]
    output = subprocess.run(command,
                            stdout=subprocess.PIPE, text=True, check=True).stdout
    return output.strip().removeprefix("Python ")


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def provenance(core, binaries, build_info, revision, adapter_commit=None):
    """Where the binaries came from: BUILD-INFO.json next to them, or a checked --revision."""
    path = build_info or binaries / "BUILD-INFO.json"
    if path.is_file():
        info = json.loads(path.read_text())
        commit = str(info.get("commit", ""))
        if not COMMIT.fullmatch(commit):
            raise SystemExit(f"{path} needs a 40-character commit")
        return {"commit": commit, "branch": info.get("branch") or "unknown",
                "tui_adapter_commit": adapter_commit or info.get("tui_adapter_commit")}
    if not revision or not COMMIT.fullmatch(revision):
        raise SystemExit(f"No {path}: pass --revision with the full 40-character commit of the binaries")
    check = subprocess.run(["git", "-C", str(core), "rev-parse", "--verify", f"{revision}^{{commit}}"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if check.returncode != 0 or check.stdout.strip() != revision:
        raise SystemExit(f"Commit {revision} does not exist in {core}")
    branch = subprocess.run(["git", "-C", str(core), "branch", "--contains", revision, "--format=%(refname:short)"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout.split()
    return {"commit": revision, "branch": branch[0] if branch else "unknown",
            "tui_adapter_commit": adapter_commit}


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


def docker_command(name, image, binaries, bundle, output, session, width, height, owner, labels=(), adapters=None):
    uid, gid = owner
    command = docker_run(name, labels) + ["--init", "--interactive", "--tty", "--network", "none"]
    command += mount(HERE, "/capture")
    command += mount(output, "/recordings", readonly=False)
    for binary in BINARIES:
        command += mount(binaries / binary, f"/input-{binary}")
    if session in TUI:
        command += mount(bundle, "/demo-bundle.tar.gz")
    if session == DOCS_CAPTURES and adapters is not None:
        command += mount(adapters, "/input-adapters")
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


def read_meta(path):
    meta = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            key, _, value = line.partition("=")
            meta[key] = value
        path.unlink()
    return meta


def screen_rows(screen, cast):
    """Rows the screen uses: the chosen frame for the dashboard, the whole run otherwise."""
    with cast.open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
        snapshots = frames(header, (json.loads(line) for line in stream))
    frame = screen["frame"]
    if isinstance(frame, dict):
        for snapshot in snapshots:
            if frame["contains"] in "\n".join("".join(cell[0] for cell in row) for row in snapshot[1]):
                snapshots = [snapshot]
                break
        else:
            raise RuntimeError(f"No frame of {cast.name} contains {frame['contains']!r}")
    return trim(header, snapshots)[0]["height"]


def screen_entry(screen_id, rows, captured_at, binaries=None):
    screen = SCREENS[screen_id]
    entry = {"id": screen_id, "session": SCREEN_PREFIX + screen_id, "cast": f"{screen_id}.cast",
             "shown": screen["shown"], "cols": screen["cols"], "rows": rows, "since": screen["since"],
             "frame": screen["frame"], "captured_at": captured_at, "script": SESSION_SCRIPT,
             "kind": "generated"}
    if screen.get("tag"):
        entry["tag"] = screen["tag"]
    if binaries is not None:
        entry["binaries"] = binaries
    return entry


def iso_time(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def recording_entry(session, cast, binaries=None):
    """The manifest entry of a demo recording, read from its cast: the file's SHA-256, the commit
    and the time that the cast header records."""
    with Path(cast).open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
    entry = {"id": session, "session": session, "cast": f"../rec/{session}.cast",
             "cast_sha256": sha256_file(cast), "since": RECORDING_SINCE,
             "core_revision": header.get("core_revision"), "captured_at": iso_time(header["timestamp"]),
             "script": SESSION_SCRIPT, "kind": "recording"}
    if binaries is not None:
        entry["binaries"] = binaries
    return entry


def check_binaries(binaries):
    if not COMMIT.fullmatch(str(binaries.get("core_commit", ""))):
        raise RuntimeError("The manifest needs the 40-character core commit of the binaries")
    for key in ("version", "daemon_version", "arch"):
        if not binaries.get(key):
            raise RuntimeError(f"The manifest needs {key}")
    if not all(binaries.get("sha256", {}).get(name) for name in BINARIES):
        raise RuntimeError("The manifest needs the sha256 of every binary")


def same_build(a, b):
    return a.get("core_commit") == b.get("core_commit") and a.get("sha256") == b.get("sha256")


def merge_entries(old_entries, old_top, binaries, entries):
    """One list of the manifest: the new entries replace the old ones with the same id. An entry
    from other binaries keeps its own `binaries`; one from a different build is dropped."""
    kept = {}
    for entry in old_entries:
        entry = dict(entry)
        if old_top and "binaries" not in entry:
            entry["binaries"] = old_top
        kept[entry["id"]] = entry
    for entry in entries:
        kept[entry["id"]] = entry
    merged, dropped = [], []
    for entry_id in sorted(kept):
        entry = kept[entry_id]
        own = entry.get("binaries")
        if own is not None and own == binaries:
            del entry["binaries"]
        elif own is not None and not same_build(own, binaries) and entry not in entries:
            dropped.append(entry)
            continue
        merged.append(entry)
    return merged, dropped


def load_captures_spec(path=HERE / "captures.txt"):
    """Parse name | actor | command entries from scripts/capture/captures.txt."""
    specs = []
    for line_no, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"{path}:{line_no}: expected 'name | actor | command'")
        name, actor, command = parts
        shown = [item.strip() for item in command.split(";") if item.strip()]
        specs.append({"name": name, "actor": actor, "shown": shown})
    return specs


def text_capture_entry(name, path, shown, binaries, captured_at):
    """The manifest entry of one plain-text docs or security capture."""
    return {
        "id": f"cap:{name}",
        "kind": "text-capture",
        "file": f"../{name}.txt",
        "sha256": sha256_file(path),
        "version": binaries["version"],
        "core_commit": binaries["core_commit"],
        "shown": list(shown),
        "captured_at": captured_at,
        "script": SESSION_SCRIPT,
    }


def merge_manifest(path, binaries, image, entries, recordings=(), captures=()):
    """Replace only the entries just recorded; every other entry keeps its own binaries. Returns the
    ids dropped because they came from a different build; a dropped screen's cast is deleted."""
    check_binaries(binaries)
    manifest = json.loads(path.read_text()) if path.is_file() else {}
    old_top = manifest.get("binaries")
    merged, dropped = merge_entries(manifest.get("screens", []), old_top, binaries, entries)
    shows, dropped_shows = merge_entries(manifest.get("recordings", []), old_top, binaries, recordings)
    caps, dropped_caps = merge_entries(manifest.get("captures", []), old_top, binaries, captures)
    document = {"schema": 1, "generated_by": "scripts/capture/capture.py", "binaries": binaries,
                "image": image, "screens": merged}
    if shows:
        document["recordings"] = shows
    if caps:
        document["captures"] = caps
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".manifest-",
                            suffix=".tmp", delete=False) as stream:
        stream.write(json.dumps(document, indent=2) + "\n")
    os.replace(stream.name, path)
    for gone in dropped:
        if gone.get("kind") != "derived":
            (path.parent / gone["cast"]).unlink(missing_ok=True)
    return [e["id"] for e in dropped] + [e["id"] for e in dropped_shows] + [e["id"] for e in dropped_caps]


def catalog_recordings(manifest_path, rec_dir, sessions):
    """Describe casts that are already in rec_dir, without recording them again. Only a cast made
    with the commit of the manifest's binaries is accepted, and it takes those binaries."""
    manifest = json.loads(manifest_path.read_text())
    top = manifest["binaries"]
    entries = []
    for session in sessions:
        cast = rec_dir / f"{session}.cast"
        entry = recording_entry(session, cast)
        if entry["core_revision"] != top["core_commit"]:
            raise SystemExit(f"{cast.name} was recorded with {entry['core_revision']}, not the manifest "
                             f"commit {top['core_commit']}: record it again")
        entries.append(entry)
    return merge_manifest(manifest_path, top, manifest["image"], [], entries)


def derive_gallery_frame(manifest_path, rec_dir):
    """Describe a logs frame from the verified TUI recording without recording anything."""
    manifest = json.loads(manifest_path.read_text())
    recording = next((entry for entry in manifest["recordings"] if entry["id"] == "tui"), None)
    if recording is None:
        raise RuntimeError("The manifest needs the TUI recording")
    cast = rec_dir / "tui.cast"
    binaries = recording.get("binaries", manifest["binaries"])
    actual = recording_entry("tui", cast)
    if actual["cast_sha256"] != recording["cast_sha256"] or not (
            actual["core_revision"] == recording["core_revision"] == binaries["core_commit"]):
        raise RuntimeError("The TUI cast does not match its manifest entry")
    with cast.open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
        snapshots = frames(header, (json.loads(line) for line in stream))
    needle = "Logs - web"
    snapshot = next((item for item in snapshots if needle in transcript_text(item[1])), None)
    if not snapshot or "Listening on" not in transcript_text(snapshot[1]):
        raise RuntimeError("The TUI cast has no usable web logs frame")

    entry = {key: recording[key] for key in ("session", "cast", "cast_sha256", "since", "captured_at", "script")}
    entry.update(id="tui-logs", shown=["oxidepm monit"], cols=header["width"],
                 rows=trim(header, [snapshot])[0]["height"], frame={"contains": needle},
                 kind="derived", tag="ui-tui adapter", binaries=binaries)
    merge_manifest(manifest_path, manifest["binaries"], manifest["image"], [entry])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, default=ROOT.parent / "oxidepm")
    parser.add_argument("--revision", help="Full commit of the supplied binaries, when there is no BUILD-INFO.json")
    parser.add_argument("--bin-dir", type=Path, help="Directory containing the Linux core binaries")
    parser.add_argument("--build-info", type=Path,
                        help="JSON with commit, branch and tui_adapter_commit (default: <bin-dir>/BUILD-INFO.json)")
    parser.add_argument("--online", action="store_true", help="Let Cargo download dependencies when building")
    parser.add_argument("--prepare-image", action="store_true",
                        help="Build the base image, the one step that needs the network, and exit")
    parser.add_argument("--tui-bundle", type=Path, help="Local ui-tui adapter archive for this architecture")
    parser.add_argument("--tui-adapter-commit", help="Commit of the adapter the bundle was built from")
    parser.add_argument("--adapters-dir", type=Path,
                        help="Directory containing the release adapter bundle (for docs-captures)")
    parser.add_argument("--out", type=Path, default=ROOT / "src/captures/rec")
    parser.add_argument("--screens-out", type=Path, default=ROOT / "src/captures/screens")
    parser.add_argument("--captures-out", type=Path, default=ROOT / "src/captures")
    parser.add_argument("--session", action="append", choices=SESSIONS, help="Repeat to select sessions")
    parser.add_argument("--container-prefix", help="Prefix for Docker container names")
    parser.add_argument("--label", action="append", default=[], help="Docker container label; repeat to add more")
    parser.add_argument("--catalog", action="store_true",
                        help="Add the casts already in --out to the manifest (no Docker, no binaries) and exit")
    parser.add_argument("--frames-only", action="store_true",
                        help="Derive gallery frames from existing casts; do not record new sessions")
    args = parser.parse_args()
    if args.frames_only:
        derive_gallery_frame(args.screens_out / "manifest.json", args.out)
        return
    if args.prepare_image:
        prepare_image()
        return
    if args.catalog:
        names = args.session or [name for name in SESSIONS if not name.startswith(SCREEN_PREFIX)
                                 and name != DOCS_CAPTURES
                                 and (args.out / f"{name}.cast").is_file()]
        for gone in catalog_recordings(args.screens_out / "manifest.json", args.out, names):
            print(f"{gone} came from other binaries and is now missing: record it again", flush=True)
        print(f"Catalogued {len(names)} recordings", flush=True)
        return
    sessions = args.session or [name for name in SESSIONS
                                if (args.tui_bundle or name not in TUI)
                                and (args.adapters_dir or name != DOCS_CAPTURES)]
    if TUI.intersection(sessions) and not args.tui_bundle:
        if args.session:
            parser.error("TUI sessions require --tui-bundle")
    if DOCS_CAPTURES in sessions and not args.adapters_dir:
        if args.session:
            parser.error("docs-captures requires --adapters-dir")
    bundle = args.tui_bundle.resolve(strict=True) if args.tui_bundle else None
    adapters_dir = args.adapters_dir.resolve(strict=True) if args.adapters_dir else None
    if args.bin_dir:
        binaries = args.bin_dir.resolve(strict=True)
        origin = provenance(args.core, binaries, args.build_info, args.revision, args.tui_adapter_commit)
    else:
        binaries, revision = build(args.core.resolve(strict=True), args.revision or "HEAD", args.online)
        origin = provenance(args.core, binaries, args.build_info, revision, args.tui_adapter_commit)
    revision = origin["commit"]
    for binary in BINARIES:
        if not (binaries / binary).is_file() or not os.access(binaries / binary, os.X_OK):
            parser.error(f"missing executable {binaries / binary}")
    tag = image_tag()
    base_id = image_id(tag)
    if base_id is None:
        print(NO_IMAGE, file=sys.stderr)
        raise SystemExit(2)
    sessions = [name for name in sessions if (bundle or name not in TUI) and (adapters_dir or name != DOCS_CAPTURES)]
    skipped = [name for name in (args.session or SESSIONS) if name not in sessions]
    if skipped:
        print(f"Skipping {', '.join(skipped)}: missing adapter bundle", flush=True)
    args.out.mkdir(parents=True, exist_ok=True)
    args.screens_out.mkdir(parents=True, exist_ok=True)
    args.captures_out.mkdir(parents=True, exist_ok=True)
    image = {"tag": tag, "id": base_id, "python": None}
    top = {"version": None, "daemon_version": None, "core_commit": revision,
           "core_branch": origin["branch"], "arch": None,
           "sha256": {name: sha256_file(binaries / name) for name in BINARIES},
           "tui_bundle_sha256": sha256_file(bundle) if bundle else None,
           "tui_adapter_commit": origin["tui_adapter_commit"] if bundle else None}
    with TemporaryDirectory(prefix=".capture-", dir=args.out) as directory:
        staging = Path(directory).resolve()
        owner = (os.getuid(), os.getgid())
        if owner[0] == 0:
            owner = (1000, 1000)
            os.chown(staging, *owner)
        for session in dict.fromkeys(sessions):
            width, height = terminal_size(session)
            header = {
                "version": 2, "width": width, "height": height, "timestamp": int(time.time()),
                "title": SESSIONS[session], "env": {"TERM": "xterm-256color", "SHELL": "/bin/sh"},
                "caption": CAPTION, "session_script": SESSION_LINK,
                "core_revision": revision,
            }
            if session in TUI:
                header["screen"] = "alternate"
            name = f"{args.container_prefix or 'oxidepm-capture'}-{uuid4().hex}"
            cast = staging / f"{session}.cast"
            print(f"Recording {session}", flush=True)
            command = docker_command(name, tag, binaries, bundle, staging, session, width, height, owner,
                                     args.label, adapters=adapters_dir)
            record(command, cast, header, name)
            if image["python"] is None:
                probe_name = f"{args.container_prefix}-{uuid4().hex}" if args.container_prefix else None
                image["python"] = image_python(tag, probe_name, args.label)
            meta = read_meta(staging / f"{session}.meta")
            if session == DOCS_CAPTURES:
                top.update({key: meta.get(key) or top[key] for key in ("version", "daemon_version", "arch")})
                captured_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                specs = load_captures_spec()
                produced = staging / "captures"
                cap_entries = []
                for spec in specs:
                    src_txt = produced / f"{spec['name']}.txt"
                    if not src_txt.is_file():
                        raise RuntimeError(f"docs-captures did not produce {spec['name']}.txt")
                    dst_txt = args.captures_out / f"{spec['name']}.txt"
                    text = src_txt.read_text(encoding="utf-8").rstrip("\n") + "\n"
                    dst_txt.write_text(text, encoding="utf-8")
                    src_txt.unlink()
                    cap_entries.append(text_capture_entry(spec["name"], dst_txt, spec["shown"], top, captured_at))
                cast.unlink(missing_ok=True)
                dropped = merge_manifest(args.screens_out / "manifest.json", top, dict(image), [], [], cap_entries)
                for gone in dropped:
                    print(f"{gone} came from other binaries and is now missing: record it again", flush=True)
                continue
            if session.startswith(SCREEN_PREFIX):
                screen_id = session.removeprefix(SCREEN_PREFIX)
                rows = screen_rows(SCREENS[screen_id], cast)
                top.update({key: meta.get(key) or top[key] for key in ("version", "daemon_version", "arch")})
                captured_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                cast.replace(args.screens_out / f"{screen_id}.cast")
                entry = screen_entry(screen_id, rows, captured_at)
                dropped = merge_manifest(args.screens_out / "manifest.json", top, dict(image), [entry])
                for gone in dropped:
                    print(f"Screen {gone} came from other binaries and is now missing: record it again", flush=True)
                continue
            render_cast(cast)
            if session == "hero":
                trace_metadata(staging, header)
            for asset in sorted(staging.iterdir()):
                asset.replace(args.out / asset.name)
            top.update({key: meta.get(key) or top[key] for key in ("version", "daemon_version", "arch")})
            dropped = merge_manifest(args.screens_out / "manifest.json", top, dict(image), [],
                                     [recording_entry(session, args.out / f"{session}.cast")])
            for gone in dropped:
                print(f"{gone} came from other binaries and is now missing: record it again", flush=True)


def terminate(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    main()
