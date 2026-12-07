# Record the screens and the demos

Every terminal screen and recording on the site comes from a real run of the OxidePM
binaries in a fresh container. A run is stored as a cast and described in
`src/captures/screens/manifest.json`. The site build draws the screens from the casts,
so building the site needs neither Docker nor the binaries.

There are two kinds of output, both described in the manifest:

- **Screens** are single terminal views drawn into the pages (`{{screen:ID}}`). Each is
  recorded by the session `screen-<id>` and stored as `src/captures/screens/<id>.cast`.
  They are listed under `screens`.
- **Demos** are the recordings on the demos page and in the home player. Each is stored as
  `src/captures/rec/<name>.cast` with light and dark SVGs next to it. They are listed under
  `recordings`, with `"kind": "recording"`.
- **Text captures** are plain-text command transcripts embedded in the docs and security
  pages (`{{cap:name}}` and ```` ```term cap="name" ````). The `docs-captures` session
  records all commands listed in `scripts/capture/captures.txt` into `src/captures/<name>.txt`
  with `NO_COLOR=1` and adds them under `captures`, with `"kind": "text-capture"`.

## What you need

Run from the website checkout on Linux with Python 3.10 or later and a local Docker
daemon. The runner uses Ubuntu 26.04 with its packaged Python interpreter. Every session
container runs with `--network none` and a fresh, temporary OxidePM home.

- **Binaries.** `oxidepm`, `oxidepmd` and `oxidepm-sandbox` for the Docker host's
  architecture (Linux only). There are two ways to supply them.
  - `--bin-dir /path/to/bin` uses binaries you already built. This is the offline path;
    nothing is built. Put `BUILD-INFO.json` next to them, or pass `--build-info <file>`:
    `{"commit": "<40 hex>", "branch": "...", "tui_adapter_commit": "...|null"}`. Without that
    file, pass `--revision` with the full 40-character commit, which has to exist in the
    checkout given by `--core`. Anything else is refused.
  - Without `--bin-dir` the runner builds the commit given by `--revision` (default `HEAD`)
    of the checkout `--core` (default `../oxidepm`) with Cargo, offline, into
    `$CAPTURE_TARGET_DIR` (default `~/.cache/oxidepm-capture-target`). Pass `--online` to let
    Cargo download crates.
- **The dashboard adapter.** For the dashboard screens and the `tui` and `tui-narrow` demos,
  pass `--tui-bundle /path/to/ui-tui.tar.gz`, an archive built for the same architecture and
  against the same core commit as the daemon, so the status schemas match. The operator
  consent in these sessions is limited to that local bundle and the temporary demo daemon.
  Without the bundle those sessions are skipped.
- **A local base image**, named after the hash of `scripts/capture/Dockerfile`
  (`oxidepm-capture-base:<8 hex>`). Build it once; this is the only step that needs the network:

```sh
python3 scripts/capture/capture.py --prepare-image
```

Recording never builds the image. If it is missing the runner prints how to build it and
exits with status 2.

## Record

```sh
python3 scripts/capture/capture.py --bin-dir /path/to/bin --tui-bundle /path/to/ui-tui.tar.gz
python3 scripts/capture/capture.py --bin-dir /path/to/bin --session screen-status-table
python3 scripts/capture/capture.py --bin-dir /path/to/bin --session hero --session top
python3 scripts/capture/capture.py --bin-dir /path/to/bin --adapters-dir /path/to/adapters --session docs-captures
```

`--session` selects one session and can be repeated. `--out` is where the demos are written
(default `src/captures/rec/`) and `--screens-out` where the screens and the manifest go
(default `src/captures/screens/`).
Use `--container-prefix` to set the Docker container name prefix and `--label` to
add a Docker label to each container. Repeat `--label` to add more than one.

The runner records one container per session and writes the manifest entry as it goes.

- A screen gets an entry under `screens`: the shown commands, terminal size, the rows used
  (blank rows below the content are dropped), the first release with that look, the frame
  that is the screen, and when it was recorded.
- A demo gets an entry under `recordings`: the cast, its SHA-256, the commit named in the
  cast header, the time, the script and the first release with that output. The SVGs show
  the last visible terminal frame; the animated ones play once at the recorded timing and
  show that frame when reduced motion is on. For `monit` the last frame is the last
  dashboard frame before the terminal returns to the shell.

The top of the manifest holds the versions, the commit, the SHA-256 of the three binaries,
the adapter bundle, the image id and the Python version. The capture script writes the manifest. The binaries entry can carry a
`development_build` flag when the version label belongs to an untagged build. The casts
are kept as recorded.

Running again replaces only what it recorded. An entry made with other binaries of the same
build (the same commit and SHA-256 values, for example with a different adapter bundle) keeps
its own `binaries` entry. An entry made with a different build is removed from the manifest and
the runner prints "record it again" with its id; for a screen, its cast is deleted too, so no
orphan file stays. Recordings are not deleted that way, because the pages still show their
SVGs, but the demos page build refuses a recording without a matching entry.

### Describe casts that already exist

`--catalog` adds the casts that are already in `--out` to the manifest without Docker and without
binaries, which is how the first set of demos was entered:

```sh
python3 scripts/capture/capture.py --catalog
```

It accepts a cast only if the commit in its header is the commit of the binaries in the manifest,
and gives the entry those binaries. Otherwise it stops and says to record that session again.

### Derive the gallery frame

Run `python3 scripts/capture/capture.py --frames-only` to refresh the gallery's Logs view.
This takes the matching frame from the manifest's verified TUI recording and writes only a
screen entry, retaining that recording's binary and bundle provenance.

### Colours

Screens use the terminal's 16 ANSI colours (no `COLORTERM`, no `NO_COLOR`), so the site palette
can theme them. In the demos, every `oxidepm status` table that the session prints through the
`status_table` helper (the `hero`, `status`, `crash-restart` and `hold-release` sessions) runs with
`NO_COLOR=1` so the columns line up. All other commands keep their colours.

### Adding a session

To add a screen, add one entry to `SCREENS` in `capture.py` (size, shown commands, frame) and one
`screen_<name>` function with a matching line in the `case` of `session.sh`. The session does its
setup with all output sent to `/dev/null` and then prints only the commands it shows.

To add a demo, add it to `SESSIONS` in `capture.py` and to the `case` of `session.sh`, then add it
to `RECS` in `scripts/demos_page.py`.

## Render, the demos page and tests

Each cast and SVG carries the caption "Recorded from a real run" and a link to the session script.
The SVGs include a `<desc>` with the text of the final frame. The hero trace
(`src/captures/rec/hero-trace.json`) records worker snapshots, daemon log lines and the policy denial
from the audit log. The Demos event replay checks the trace schema and uses only its
ordered event kinds and elapsed times. The terminal recording remains available separately.
The recordings keep the run's timestamps and measurements, so values such as
PIDs and uptime can vary.

Re-render a cast without Docker with:

```sh
python3 scripts/capture/render.py src/captures/rec/hero.cast
```

`scripts/capture/still.py` renders one frame of a cast as a still in both themes, for use outside
the build. The site pages do not use it: the screens on the home page are drawn from the casts in
`src/captures/screens/` by the build (see "Generated screens" in the top-level README).

After recording again, run `python3 scripts/demos_page.py` to refresh `src/pages/demos.html`, then the
site build. The script reads the version, commit and time from each recording's manifest entry and stops
if a cast does not match its entry (its SHA-256, or the commit in its header against the commit of the
binaries).

Run the tests with:

```sh
python3 -m unittest discover -s scripts/capture
python3 -m unittest discover -s scripts
```
