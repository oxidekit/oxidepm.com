"""Write src/pages/demos.html from the recording list. Run from the site root:

    python3 scripts/demos_page.py

Image sizes come from each recording's SVG, so re-run it after recording again.
The page shows the dark recordings in window frames, captioned with what happens. What it says
about each recording (the version, the commit, when it was made) comes from that recording's
entry in the screens manifest, and the run stops if the cast does not match that entry.
"""
import hashlib
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import screens  # noqa: E402
from render import frames, transcript_text, trim  # noqa: E402

site = Path(__file__).resolve().parent.parent
MANIFEST = screens.load_manifest(site)
SHOW_DIR = site / "src" / "captures" / "screens"


def recording_facts(name):
    """The manifest entry of a recording, checked against its cast: the SHA-256 of the file, and the
    commit in its header against the commit of the binaries the entry names."""
    entries = {e["id"]: e for e in MANIFEST.get("recordings", [])}
    if name not in entries:
        raise SystemExit(f"recording {name} has no entry in the manifest: run capture.py --catalog")
    entry = entries[name]
    cast = (SHOW_DIR / entry["cast"]).resolve()
    if hashlib.sha256(cast.read_bytes()).hexdigest() != entry["cast_sha256"]:
        raise SystemExit(f"{cast.name} does not match its manifest entry: record it again or run capture.py --catalog")
    header = json.loads(cast.read_text(encoding="utf-8").split("\n", 1)[0])
    binaries = screens.binaries_of(MANIFEST, entry)
    if not (header.get("core_revision") == entry["core_revision"] == binaries.get("core_commit")):
        raise SystemExit(f"{cast.name} was not recorded with the commit of the binaries in the manifest")
    return entry, binaries, cast


def final_frame(cast):
    """The text of the last frame the recording shows, for readers that cannot see the animation."""
    lines = cast.read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])
    snapshots = frames(header, [json.loads(line) for line in lines[1:]])
    return transcript_text(trim(header, snapshots)[1][-1][1])


# name, outcome title, what happens, window title, wide card
RECS = [
    ("hero", "The short tour",
     "Start three apps, read their status, watch a worker crash and come back, then see an AI agent refused.",
     "oxidepm start", True),
    ("crash-restart", "A crash fixes itself",
     "The worker fails on a job. OxidePM waits out the backoff, starts it again, and the log shows what happened.",
     "oxidepm status", False),
    ("agent-denied", "An agent is refused",
     "On its own socket an agent may read the logs, but its stop of a protected app is refused and audited.",
     "oxidepm stop web  (as ai:demo-agent)", False),
    ("hold-release", "Hold a start",
     "A hold with a reason keeps the worker from being started until a person releases it.",
     "oxidepm hold worker", False),
    ("import-procfile", "A Procfile becomes apps",
     "Each Procfile entry becomes an app, grouped under one project, with PORT set.",
     "oxidepm import procfile", False),
    ("reap-list", "What a job left behind",
     "A batch job leaves a process behind. OxidePM finds it through the job's recorded session, never by name.",
     "oxidepm reap --list", False),
    ("status", "Status for people and scripts",
     "The status table, then the same apps as JSON that a script or status bar can read.",
     "oxidepm status --json", False),
    ("install-start", "First run",
     "Check both programs and the daemon, start three apps from a config file, then ask the web app for a page.",
     "oxidepmd --check", False),
    ("top", "Live process view",
     "The per-process view that refreshes every two seconds.",
     "oxidepm top", False),
    ("tui", "The terminal dashboard",
     "The ui-tui adapter: every app at a glance, a stop that asks first and is declined, then an app's logs.",
     "oxidepm monit", True),
    ("tui-narrow", "The dashboard in a small window",
     "The same dashboard in a 64 by 22 terminal.",
     "oxidepm monit", False),
]

cards = []
for name, title, blurb, bar, wide in RECS:
    svg = (site / "src" / "captures" / "rec" / f"{name}-dark-animated.svg").read_text(encoding="utf-8")
    w, h = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg).groups()
    entry, binaries, cast = recording_facts(name)
    version = binaries["version"].split()[-1]
    tag_html = f' <em>{screens.base(entry["since"])}</em>' if screens.is_new(entry["since"], build.RELEASE_VERSION) else ""
    facts = (f'From {html.escape(screens.build_label(version, build.RELEASE_VERSION))}, '
             f'commit <code>{entry["core_revision"][:7]}</code>, recorded {entry["captured_at"][:10]}.')
    transcript = html.escape(final_frame(cast), quote=False)
    src = f"/assets/rec/{name}-dark-animated.svg"
    cards.append(f'''  <article class="demo-card{' narrow-shot' if name == 'tui-narrow' else ''}" id="{name}">
    <figure class="hm-window demo-window" id="fig-{name}">
      <div class="hm-window-bar"><span class="hm-window-dots" aria-hidden="true"><i></i><i></i><i></i></span><span>{html.escape(bar)}</span><button type="button" class="hm-replay" data-replay="fig-{name}">Replay</button></div>
      <div class="rec-scroll" tabindex="0" role="group" aria-label="{html.escape(title, quote=True)}, scrolls sideways on a narrow screen"><a href="{src}" title="Open full size"><img src="{src}" width="{w}" height="{h}" style="min-width:{round(int(w) * screens.MIN_SCALE)}px" loading="lazy" alt="Recording: {html.escape(title, quote=True)}"></a></div>
      <p class="screen-hint" aria-hidden="true">Scrolls sideways</p>
    </figure>
    <div class="demo-meta">
      <h2>{html.escape(title)}{tag_html}</h2>
      <p>{html.escape(blurb)}</p>
      <p class="demo-facts">{facts}</p>
      <details class="demo-text"><summary>Read the final screen as text</summary><pre>{transcript}</pre></details>
    </div>
  </article>''')

RECORDED = MANIFEST["binaries"]["version"].split()[-1]
versions = sorted({screens.binaries_of(MANIFEST, e)["version"].split()[-1] for e in MANIFEST["recordings"]})
if versions != [RECORDED]:
    raise SystemExit("the recordings were made with more than one version: " + ", ".join(versions))
RECORDED_COMMIT = MANIFEST["binaries"]["core_commit"][:7]
if RECORDED == build.PRERELEASE_VERSION or not screens.is_prerelease(RECORDED, build.RELEASE_VERSION):
    recorded_line = f"All of them were recorded with oxidepm {RECORDED}."
    install_line = f"To try them, run <code>oxidepm update --version {RECORDED}</code>."
else:
    recorded_line = (f"All of them were recorded with a {RECORDED} development build (commit <code>{RECORDED_COMMIT}</code>), "
                     "which is not released yet.")
    install_line = (f"The newest pre-release you can install is {{{{prerelease_version}}}} "
                    "(<code>oxidepm update --version {{prerelease_version}}</code>), and its output looks plainer.")

page = f'''title: See OxidePM run: terminal recordings of real sessions
description: Recordings of real OxidePM sessions on Linux: start apps, JSON status, crash and restart, Procfile import, holds, an AI agent refused, job cleanup, dashboards.
path: /demos/
nav: demos
---
<main id="main">
<section class="stage demo-hero" aria-labelledby="demos-title">
  <div class="wrap">
    <span class="hm-eyebrow">See it in action</span>
    <h1 id="demos-title" class="display hm-title">Real sessions, <span class="hm-title-2">recorded.</span></h1>
    <p class="hm-lede">Each recording was made by a <a href="https://github.com/oxidekit/oxidepm.com/blob/main/scripts/capture/session.sh">script</a> against a real OxidePM build in a fresh container. Select one to open it full size. The <a href="/assets/screens/manifest.json">manifest</a> lists each recording with the SHA-256 of its cast, the commit of the build and the time.</p>
    <p class="hm-fine">{recorded_line} The current release is {{{{release_version}}}}, so what you see here is newer than that release, including the new status table. Releases before it print plainer output, and items marked {screens.base(RECORDED)} are not in {{{{release_version}}}}. {install_line}</p>
  </div>
</section>

<section class="wrap section demo-list" aria-label="Recordings">
<div class="demo-grid">
{chr(10).join(cards)}
</div>
</section>
</main>
'''
(site / "src" / "pages" / "demos.html").write_text(page, encoding="utf-8")
print("wrote", len(RECS), "recordings")
