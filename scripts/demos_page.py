"""Write src/pages/demos.html from the recording list. Run from the site root:

    python3 scripts/demos_page.py

Image sizes come from each recording's SVG, so re-run it after recording again.
The page shows the dark recordings in window frames, captioned with what happens.
"""
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import screens  # noqa: E402

site = Path(__file__).resolve().parent.parent
# the version the recordings were made with comes from the screens manifest, the release from build.py
RECORDED = screens.load_manifest(site)["binaries"]["version"].split()[-1]
NEW = screens.base(RECORDED)
# name, outcome title, what happens, window title, new-in-0.5.0 tag, wide card
RECS = [
    ("hero", "The short tour",
     "Start three apps, read their status, watch a worker crash and come back, then see an AI agent refused.",
     "oxidepm start", None, True),
    ("crash-restart", "A crash fixes itself",
     "The worker fails on a job. OxidePM waits out the backoff, starts it again, and the log shows what happened.",
     "oxidepm status", None, False),
    ("agent-denied", "An agent is refused",
     "On its own socket an agent may read the logs, but its stop of a protected app is refused and audited.",
     "oxidepm stop web  (as ai:demo-agent)", None, False),
    ("hold-release", "Hold a start",
     "A hold with a reason keeps the worker from being started until a person releases it.",
     "oxidepm hold worker", NEW, False),
    ("import-procfile", "A Procfile becomes apps",
     "Each Procfile entry becomes an app, grouped under one project, with PORT set.",
     "oxidepm import procfile", NEW, False),
    ("reap-list", "What a job left behind",
     "A batch job leaves a process behind. OxidePM finds it through the job's recorded session, never by name.",
     "oxidepm reap --list", NEW, False),
    ("status", "Status for people and scripts",
     "The status table, then the same apps as JSON that a script or status bar can read.",
     "oxidepm status --json", None, False),
    ("install-start", "First run",
     "Check both programs and the daemon, start three apps from a config file, then ask the web app for a page.",
     "oxidepmd --check", None, False),
    ("top", "Live process view",
     "The per-process view that refreshes every two seconds.",
     "oxidepm top", None, False),
    ("tui", "The terminal dashboard",
     "The ui-tui adapter: every app at a glance, a stop that asks first and is declined, then an app's logs.",
     "oxidepm monit", None, True),
    ("tui-narrow", "The dashboard in a small window",
     "The same dashboard in a 64 by 22 terminal.",
     "oxidepm monit", None, False),
]

cards = []
for name, title, blurb, bar, tag, wide in RECS:
    svg = (site / "src" / "captures" / "rec" / f"{name}-dark-animated.svg").read_text(encoding="utf-8")
    w, h = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg).groups()
    tag_html = f' <em>{tag}</em>' if tag else ""
    src = f"/assets/rec/{name}-dark-animated.svg"
    cards.append(f'''  <article class="demo-card{' narrow-shot' if name == 'tui-narrow' else ''}" id="{name}">
    <figure class="hm-window demo-window" id="fig-{name}">
      <div class="hm-window-bar"><span class="hm-window-dots" aria-hidden="true"><i></i><i></i><i></i></span><span>{html.escape(bar)}</span><button type="button" class="hm-replay" data-replay="fig-{name}">Replay</button></div>
      <a href="{src}" title="Open full size"><img src="{src}" width="{w}" height="{h}" loading="lazy" alt="Recording: {html.escape(title, quote=True)}"></a>
    </figure>
    <div class="demo-meta">
      <h2>{html.escape(title)}{tag_html}</h2>
      <p>{html.escape(blurb)}</p>
    </div>
  </article>''')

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
    <p class="hm-lede">Each recording was made by a <a href="https://github.com/oxidekit/oxidepm.com/blob/main/scripts/capture/session.sh">script</a> against a real OxidePM build in a fresh container. Nothing is mocked up. Select one to open it full size.</p>
    <p class="hm-fine">Recorded with {RECORDED}{", a pre-release" if screens.is_prerelease(RECORDED, build.RELEASE_VERSION) else ""}. Items marked {NEW} are not in {{{{release_version}}}}, the current release; to try them, run <code>oxidepm update --version {RECORDED}</code>.</p>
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
