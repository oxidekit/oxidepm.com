# Record the screens

Every terminal screen on the site comes from a real run of the OxidePM binaries
in a fresh container. A screen is recorded once, stored as a cast and described in
`src/captures/screens/manifest.json`. The site build draws it from the cast, so
building the site needs neither Docker nor the binaries.

Inputs, all local:

- A directory with `oxidepm`, `oxidepmd` and `oxidepm-sandbox` built for the Docker
  host's architecture (Linux only). Pass it with `--bin-dir`. Nothing here runs Cargo.
- Where the binaries came from. Put `BUILD-INFO.json` next to them, or pass
  `--build-info <file>`: `{"commit": "<40 hex>", "branch": "...", "tui_adapter_commit": "...|null"}`.
  Without that file, pass `--revision` with the full 40-character commit, which has
  to exist in the checkout given by `--core`. Anything else is refused.
- For the dashboard screens, `--tui-bundle` with the `ui-tui` adapter archive built
  against the same core commit. Without it the two dashboard screens are skipped.
- A local base image. It is named after the hash of `scripts/capture/Dockerfile`
  (`oxidepm-capture-base:<8 hex>`). Build it once, the only step that needs the network:

```sh
python3 scripts/capture/capture.py --prepare-image
```

Recording never builds the image. If it is missing the runner prints how to build
it and exits with status 2. Every session container runs with `--network none`.

```sh
python3 scripts/capture/capture.py --bin-dir /path/to/bin --tui-bundle /path/to/ui-tui.tar.gz
python3 scripts/capture/capture.py --bin-dir /path/to/bin --session screen-status-table
```

The runner records one container per session. For each screen it copies the cast to
`src/captures/screens/<id>.cast` and merges one entry into `manifest.json`: the shown
commands, terminal size, the rows used (blank rows below the content are dropped),
the first release with that look, the frame that is the screen, and when it was recorded.
The top of the manifest holds the versions, the commit, the SHA-256 of the three
binaries, the adapter bundle, the image id and the Python version. Running again
replaces only the screens it recorded; a screen from other binaries keeps its own
`binaries` entry. The manifest is written only by this script.

Screens use the terminal's 16 ANSI colours (no `COLORTERM`, no `NO_COLOR`), so the
site palette can theme them. The casts are not edited after recording.

To add a screen, add one entry to `SCREENS` in `capture.py` (size, shown commands,
frame) and one `screen_<name>` function with a matching line in the `case` of
`session.sh`. The session does its setup with all output sent to `/dev/null` and then
prints only the commands it shows. The manifest row appears when it is recorded.

# Record the terminal demos

Run from the website checkout on Linux with Python 3.10 or later and a local
Docker daemon. The runner uses Ubuntu 26.04 with its packaged Python interpreter.
The demo containers have no external network access and each gets a fresh,
temporary OxidePM home. The website build can run independently.

```sh
python3 scripts/capture/capture.py --bin-dir /path/to/bin
```

The binaries need to contain the `hold` and `reap` commands. Without `--bin-dir` the runner
builds the given checkout's current commit (`--core ../oxidepm`) in its own Cargo target directory
(`$CAPTURE_TARGET_DIR`, default `~/.cache/oxidepm-capture-target`). Pass `--revision` to choose another commit without
switching the checkout. Cargo uses its local cache by default. Pass `--online`
to allow it to download build dependencies. To reuse existing core binaries
for the Docker host's architecture, pass `--bin-dir` with a directory containing
`oxidepm`, `oxidepmd`, and `oxidepm-sandbox`. With prebuilt binaries,
`--revision` records their source revision.

For the dashboard recordings, pass `--tui-bundle /path/to/ui-tui.tar.gz` with a
trusted local archive built for the same architecture. The adapter repository's
bundle builder can package the `ui-tui` executable and its manifest. Build it
against the same core revision as the daemon so the status schemas match. The operator
consent in these recordings is limited to that local bundle and the temporary
demo daemon. With the bundle supplied, the dashboard opens at both 104×36 and
64×22, previews a stop, declines it, and switches to the web app's logs. The core
`top` recording requires only the core binaries.

Use `--session` to record one session or repeat it to select several. Use
`--out` to choose where to write recordings. The default is `src/captures/rec/`.
For each completed session, the runner writes its cast and light/dark still and
animated SVGs together. Status tables run with terminal colours disabled so the
columns align.
The SVGs show the last visible terminal frame as a still. For `monit` this is
the last dashboard frame before the terminal returns to the shell. The animated
versions show the same final frame with reduced motion enabled. They play once
using the recorded timing. Re-render a cast without Docker with:

```sh
python3 scripts/capture/render.py src/captures/rec/hero.cast
```

Each cast and SVG contains the caption “Recorded from a real run” and a link to
the session script. The hero trace records worker snapshots, daemon log lines,
and the policy denial from the audit log. The recordings retain the run's
timestamps and measurements, so values such as PIDs and uptime can vary.

Run the renderer tests with:

```sh
python3 -m unittest discover -s scripts/capture
```

## Stills and the recordings page

`scripts/capture/still.py` renders one frame of a cast as a still in both themes, for use outside
the build. The site pages do not use it: the screens on the home page are drawn from the casts in
`src/captures/screens/` by the build (see "Generated screens" in the top-level README).
Recordings are trimmed to the rows they use. After recording again, run
`python3 scripts/demos_page.py` to refresh `src/pages/demos.html`, then the site build.
