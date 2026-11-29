# Record the terminal demos

Run from the website checkout on Linux with Python 3.10 or later and a local
Docker daemon. The runner uses Ubuntu 26.04 with its packaged Python interpreter.
The demo containers have no external network access and each gets a fresh,
temporary OxidePM home. The website build can run independently.

```sh
python3 scripts/capture/capture.py --core ../oxidepm
```

The core checkout needs to contain the `hold` and `reap` commands. The runner
builds the given checkout's current commit in its own Cargo target directory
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

`scripts/capture/still.py` renders one frame of a cast as a still in both themes, for the
product panels on the home page (the dashboard frame is
`still.py src/captures/rec/tui.cast --contains "Stop 'web'?" --rows 13 --name tui-processes`).
Recordings are trimmed to the rows they use. After recording again, run
`python3 scripts/demos_page.py` to refresh `src/pages/demos.html`, then the site build.
