# oxidepm.com

The public website of [OxidePM](https://github.com/oxidekit/oxidepm), published with GitHub Pages at oxidepm.com.

It is plain static HTML, one stylesheet and a little vanilla JavaScript. There are no trackers, no cookies, no analytics and no third-party requests: the fonts are self-hosted.

## Layout

The generated site is committed at the repository root, so Pages can serve the root of the `main` branch as it is.

| Path | What |
|---|---|
| `index.html`, `adapters/`, `docs/`, `security/`, `404.html` | The pages (generated) |
| `assets/` | `site.css`, `site.js` (generated) and `fonts/` with their licences |
| `install.sh` | The installer served at `/install.sh` |
| `CNAME`, `.nojekyll`, `favicon.svg`, `og-image.png` | Pages files and the social preview image |
| `robots.txt`, `sitemap.xml`, `llms.txt`, `llms-full.txt` | Crawler and AI-reader files (generated) |
| `docs/**/<page>.md` | The Markdown of each docs page, next to its HTML (generated) |
| `src/` | Sources: page templates, docs in Markdown (with a title and a description for search in `src/docs/nav.json`), styles, script, adapter list, captured terminal output, `og-image.html` |
| `scripts/build.py` | The generator (Python 3, standard library only) |

## Build and preview

```sh
scripts/preview.sh --out "$HOME/.cache/oxidepm/site-preview" 8937
```

Open http://127.0.0.1:8937/ and stop the server with Ctrl-C. The helper checks its output directory
before building, checks the built site offline, and binds only to loopback. Use a dedicated directory
outside the checkout. An empty directory or one created by the same preview helper can be reused.
Use `PREVIEW_DIR` to set the output directory and omit the port to use 8937. The owner can inspect
this local preview before publishing separately.

To write the committed output, run `python3 scripts/build.py`. To build and check in a separate
directory without serving anything, run `python3 scripts/build.py --out DIR` and
`python3 scripts/check.py DIR`. The checker validates local links and fragments, loaded resources,
page structure, accessibility basics, metadata, the sitemap, and file sizes. It also checks the
recorded screens and the versions named in install commands.

Edit files in `src/`, run the build, and commit the sources together with the generated output. `src/captures/` holds sample terminal output that was recorded from a real build of OxidePM; the pages include it by name.

## Generated screens

Every terminal screen on the home page is drawn at build time from a recording of the real `oxidepm` binary. Nothing on those pages is typed by hand.

- **Ask for one.** In a page source under `src/pages/`, write `{{screen:ID}}` for the screen alone or `{{window:ID}}` for the screen inside a window frame. Options follow after `|`: `{{screen:crash-log|pal=dark|class=hm-shot}}`. `pal=dark` always uses the dark colours (for the dark bands); `pal=auto` follows the theme of the page.
- **What is drawn.** An inline SVG that holds its own text (selectable, with a plain transcript for readers that cannot see it), a visible caption with the commands shown, the version of the binary, a link to the recording script and a link to the manifest. The colours are the 16 terminal colours, set by CSS from the palettes in `scripts/capture/render.py`, so light and dark need no second image.
- **Where it comes from.** `src/captures/screens/manifest.json` lists every screen with its binary version, commit and checksums; the recordings (asciicast files) are next to it. Both are written by `scripts/capture/capture.py`, never by hand. The build needs only these files, no Docker and no network. To record or add a screen, see `scripts/capture/README.md`.
- **Labels.** A screen recorded with a pre-release binary says so in its caption. A screen whose content first shipped in a newer release than `RELEASE_VERSION` in `scripts/build.py` also gets the badge "new in X.Y.Z". When `RELEASE_VERSION` moves to that release and the screens are recorded again from the final binary, the labels go away without an edit.
- **Check.** `python3 scripts/check.py` (the build runs the same checks) fails when a page uses a retired hand-built panel, a screen has no manifest entry or recording, a manifest entry has no commit, version or checksum, a built screen lacks its size, title or transcript, or a terminal panel in a page or docs source shows typed text instead of a recording. Sources that still have such a panel are listed in `scripts/screens-legacy.txt`; the build prints how many are left.
- **Preview elsewhere.** `python3 scripts/build.py --out DIR` writes the site to another directory, for example to serve it locally without touching the committed output.

Run the tests with `python3 -m unittest discover -s scripts`.

## How-it-works diagrams

Keep diagram sources in `src/diagrams/` and include them with `{{diagram:name}}` inside a figure
with a visible caption. Give the SVG explicit dimensions, a matching viewBox, a title and a
description. Use the site colour tokens and label outcomes in text. The build checks the SVG
markup and gives each diagram instance its own title, description and arrow IDs.

## Search, sharing and AI readers

`build.py` writes, from the same sources as the pages:

- the title, description, canonical URL, Open Graph and Twitter tags of every page, JSON-LD (SoftwareApplication and WebSite on the home page, BreadcrumbList on the others, TechArticle on docs pages), and `sitemap.xml` with `lastmod` taken from the last git commit of the page's source (today for a source with uncommitted changes);
- `robots.txt`, which allows every crawler, the AI crawlers by name too, and lists the sitemap;
- `llms.txt` (a summary and links to the docs) and `llms-full.txt` (every docs page in Markdown), and one `.md` file next to each docs page, so they cannot drift from the pages.

A new docs page needs a `seo_title` (up to about 60 characters) and a `description` (up to 160) in `src/docs/nav.json`. The build warns about longer ones and stops when they are missing.

`og-image.png` (1200 by 630) is rendered from `src/og-image.html` and committed. After changing that file, render it again:

```sh
chromium --headless --no-sandbox --hide-scrollbars --force-device-scale-factor=1 \
  --window-size=1200,630 --virtual-time-budget=5000 \
  --screenshot=og-image.png file://$PWD/src/og-image.html
```

## Release updates

Set `RELEASE_VERSION` in `scripts/build.py` when the site moves to a new release. The build uses it on the home page, in the install and upgrade docs, in structured data and in the plain-text exports. Check the release archives and the adapter installation instructions before rebuilding.

`BENCHMARK_VERSION` is the release the benchmark and soak results were measured on. It does not follow `RELEASE_VERSION`: change it only together with new data under `src/benchmarks/`.

`src/` and `scripts/` are in the served root because Pages serves the repository root. They contain nothing that is not already public in the repository.

## Publish

In the repository settings choose Pages, source "Deploy from a branch", branch `main`, folder `/ (root)`, and set the custom domain to `oxidepm.com`.

## Fonts

Barlow, Barlow Condensed and JetBrains Mono, Latin subsets as woff2 files from the Fontsource packages, under the SIL Open Font License 1.1. The licence texts are in `assets/fonts/`.
