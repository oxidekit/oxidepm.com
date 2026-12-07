"""Generated terminal screens for the pages.

A page asks for a screen with {{screen:ID}} (the screen alone) or {{window:ID}} (the screen inside
a window frame). Each id has an entry in src/captures/screens/manifest.json and a recording
(asciicast) next to it. The recording is replayed here, at build time, into an inline SVG that
carries its text, so nothing is drawn by hand and nothing needs Docker or the binaries.

Standard library only. The terminal emulator is the one in scripts/capture/render.py.
"""

import hashlib
import html
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent / "capture"))

from render import PALETTES, SESSION_LINK, Screen, frames, transcript_text, trim  # noqa: E402

MANIFEST_URL = "/assets/screens/manifest.json"
TRANSCRIPT_LIMIT = 3000
# a screen is never drawn smaller than this share of its natural size (13px text), so the text stays
# about 11px or more; a narrower container scrolls sideways instead
MIN_SCALE = 0.85
RETIRED_CLASSES = ("hm-panel", "hm-apps", "hm-card-crash", "hm-card-deny", "hm-request")
LEGACY_FILE = "scripts/screens-legacy.txt"
WARNINGS = []
# set by build.py: the newest pre-release that is published; a build of any other pre-release is a development build
PUBLISHED_PRERELEASE = None

TOKEN = re.compile(r"\{\{(screen|window):([a-z0-9-]+)((?:\|[a-z]+=[^|}]*)*)\}\}")
CAP_TOKEN = re.compile(r"\{\{cap:([a-z0-9-]+)\}\}")


# ---------------------------------------------------------------- versions

def parse_version(text):
    """"oxidepm 0.5.0-rc.4" or "0.5.0-rc.4" gives ((0, 5, 0), "rc.4"); the pre part is "" when none."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?", text or "")
    if not match:
        raise ValueError(f"not a version: {text!r}")
    return tuple(int(match[i]) for i in (1, 2, 3)), match[4] or ""


def base(text):
    """The release a version belongs to, without its pre-release part: "0.5.0"."""
    return ".".join(str(n) for n in parse_version(text)[0])


def build_label(version, release, development_build=False):
    """How a caption names the build a screen came from: "oxidepm 0.5.0-rc.3, a pre-release" for a published
    pre-release, "a 0.5.0-rc.4 development build" for one that cannot be installed, "oxidepm 0.4.0" for a release."""
    version = version.split()[-1]
    if development_build:
        return f"a {version} development build"
    if not is_prerelease(version, release):
        return f"oxidepm {version}"
    if PUBLISHED_PRERELEASE and version == PUBLISHED_PRERELEASE:
        return f"oxidepm {version}, a pre-release"
    return f"a {version} development build"


def is_prerelease(version, release):
    numbers, pre = parse_version(version)
    return bool(pre) or numbers != parse_version(release)[0]


def is_new(since, release):
    return parse_version(since)[0] > parse_version(release)[0]


# ---------------------------------------------------------------- manifest

def load_manifest(root=ROOT):
    return json.loads((Path(root) / "src" / "captures" / "screens" / "manifest.json").read_text(encoding="utf-8"))


def entry_of(manifest, screen_id):
    for entry in manifest.get("screens", []):
        if entry.get("id") == screen_id:
            return entry
    raise KeyError(screen_id)


def binaries_of(manifest, entry):
    return entry.get("binaries") or manifest.get("binaries") or {}


# ---------------------------------------------------------------- rendering

def cells(text):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text if not unicodedata.combining(c))


def pick_frame(entry, snapshots):
    frame = entry.get("frame", "last")
    if isinstance(frame, dict):
        needle = frame["contains"]
        for stamp, snapshot in snapshots:
            if needle in "\n".join("".join(cell[0] for cell in row) for row in snapshot):
                return snapshot
        raise ValueError(f"no frame of {entry['cast']} contains {needle!r}")
    return snapshots[-1][1]


def load_snapshot(root, entry):
    path = Path(root) / "src" / "captures" / "screens" / entry["cast"]
    if entry.get("kind") == "derived" and hashlib.sha256(path.read_bytes()).hexdigest() != entry.get("cast_sha256"):
        raise ValueError(f"{entry['id']}: the cast has changed; refresh the derived frame")
    with path.open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
        snapshots = frames(header, (json.loads(line) for line in stream))
    snapshot = pick_frame(entry, snapshots)
    rows = entry["rows"]
    if not isinstance(rows, int) or rows < 1:
        raise ValueError(f"{entry['id']}: rows must be a positive number")
    if isinstance(entry.get("frame"), dict):
        snapshots = [(0.0, snapshot)]
    used = trim(header, snapshots)[0]["height"]
    if used != rows:
        raise ValueError(f"{entry['id']}: the recording uses {used} rows, the manifest says {rows}")
    return header, fit(snapshot[:rows])


def inked(cell):
    """True when a cell shows something: a character, or a background that is not the default."""
    char, style = cell
    return bool(char.strip()) or style.bg is not None or style.reverse


def fit(snapshot):
    """The rows down to the last one that shows something, so the frame ends at the last line."""
    used = 0
    for row_num, row in enumerate(snapshot):
        if any(inked(cell) for cell in row):
            used = row_num + 1
    return snapshot[:max(used, 1)]


def used_columns(snapshot):
    """How many columns the rows reach, so the frame is not wider than its content."""
    reach = 0
    for row in snapshot:
        for col, cell in enumerate(row):
            if inked(cell):
                reach = max(reach, col + 1)
    return max(reach, 1)


def transcript(snapshot):
    text = transcript_text(snapshot)
    if len(text) > TRANSCRIPT_LIMIT:
        raise ValueError(f"transcript is {len(text)} characters, the limit is {TRANSCRIPT_LIMIT}")
    return text


def class_of(token, kind):
    """A palette token (index, "fg", "bg" or "sel") as a CSS class, or None for the defaults."""
    if isinstance(token, int):
        return ("k" if kind == "text" else "g") + str(token)
    return {"text": {"fg": None, "bg": "kb", "sel": "ks"}, "rect": {"fg": "gf", "bg": None, "sel": "sc-sel"}}[kind][token]


def spec(value, default, screen_id):
    """One colour of a cell as a palette token. A colour outside the 16 is kept as a hex value."""
    if value is None:
        return default
    if isinstance(value, int) and value < 16:
        return value
    if isinstance(value, int):
        from render import color
        value = color(value, None, PALETTES["dark"][3])
    WARNINGS.append(f"warning: screen {screen_id} uses a colour outside the 16 ANSI colours: {value}")
    return value


def rows_svg(snapshot, screen_id):
    out = []
    for row_num, row in enumerate(snapshot):
        col = 0
        top = 8 + row_num * 17
        while col < len(row):
            start = col
            style = row[start][1]
            while col < len(row) and row[col][1] == style:
                col += 1
            text = "".join(cell[0] for cell in row[start:col]).rstrip()
            ink = spec(style.fg, "fg", screen_id)
            paper = "sel" if style.bg == 8 else spec(style.bg, "bg", screen_id)
            if style.reverse:
                ink, paper = paper, ink
            x = 12 + start * 8
            fill_rect = fill_text = ""
            if isinstance(paper, str) and paper.startswith("#"):
                fill_rect = f' fill="{paper}"'
                rect_class = None
            else:
                rect_class = class_of(paper, "rect")
            if rect_class or fill_rect:
                klass = f' class="{rect_class}"' if rect_class else ""
                out.append(f'<rect{klass} x="{x}" y="{top}" width="{(col - start) * 8}" height="17"{fill_rect}/>')
            if not text:
                continue
            classes = []
            if isinstance(ink, str) and ink.startswith("#"):
                fill_text = f' fill="{ink}"'
            else:
                token = class_of(ink, "text")
                if token:
                    classes.append(token)
            if style.bold:
                classes.append("b")
            if style.dim:
                classes.append("d")
            klass = f' class="{" ".join(classes)}"' if classes else ""
            out.append(f'<text{klass} x="{x}" y="{top + 13}"{fill_text} textLength="{cells(text) * 8}" '
                       f'lengthAdjust="spacingAndGlyphs" xml:space="preserve">{html.escape(text, quote=False)}</text>')
    return "\n".join(out)


def caption_html(manifest, entry, release):
    binaries = binaries_of(manifest, entry)
    version = binaries.get("version", "")
    commands = " then ".join(f"<code>{html.escape(c)}</code>" for c in entry["shown"])
    parts = [commands]
    label = "from " + html.escape(build_label(version, release, binaries.get("development_build", False)))
    parts.append(label)
    core = binaries.get("core_commit", "")
    if re.fullmatch(r"[0-9a-f]{40}", core):
        parts.append(f"core <code>{core[:8]}</code>")
    adapter = binaries.get("tui_adapter_commit") if entry.get("tag") == "ui-tui adapter" else None
    if adapter and re.fullmatch(r"[0-9a-f]{40}", adapter):
        parts.append(f"<code>ui-tui</code> <code>{adapter[:8]}</code>")
    parts.append("Recorded from a real run")
    cast = html.escape(urljoin(MANIFEST_URL, entry["cast"]), quote=True)
    parts.append(f'<a href="{cast}">cast</a>')
    parts.append(f'<a href="{html.escape(SESSION_LINK, quote=True)}">script</a>')
    parts.append(f'<a href="{MANIFEST_URL}">manifest</a>')
    text = " · ".join(parts)
    if is_new(entry["since"], release):
        text += f' <em class="screen-new">new in {base(entry["since"])}</em>'
    return f"<figcaption>{text}</figcaption>"


def screen_fragment(screen_id, pal="auto", root=ROOT, manifest=None, release="0.4.0", uid=None, extra_class=""):
    """The <figure> of one screen: an inline SVG that holds its own text, a transcript for readers
    that cannot see it, and a visible caption. Colours come from CSS classes, never from the SVG."""
    if pal not in ("dark", "auto"):
        raise ValueError(f"palette must be dark or auto, not {pal!r}")
    manifest = manifest or load_manifest(root)
    entry = entry_of(manifest, screen_id)
    header, snapshot = load_snapshot(root, entry)
    uid = uid or screen_id
    width, height = 24 + min(entry["cols"], used_columns(snapshot)) * 8, 16 + len(snapshot) * 17
    shown = " then ".join(entry["shown"])
    text = transcript(snapshot)
    label = html.escape(entry["shown"][0] if len(entry["shown"]) == 1 else shown, quote=True)
    classes = ("screen " + extra_class).strip()
    return (
        f'<figure class="{html.escape(classes, quote=True)}" data-screen="{screen_id}" data-pal="{pal}">'
        f'<div class="screen-scroll" tabindex="0" role="group" aria-label="{label}, scrolls sideways on a narrow screen">'
        f'<svg class="screen-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" style="min-width:{round(width * MIN_SCALE)}px" role="img" aria-labelledby="{uid}-t {uid}-d">'
        f'<title id="{uid}-t">Terminal: {html.escape(shown)}</title>'
        f'<desc id="{uid}-d">{html.escape(text, quote=False)}</desc>'
        f'<rect class="sc-bg" width="{width}" height="{height}"/>\n'
        f'{rows_svg(snapshot, screen_id)}\n'
        f'</svg></div><p class="screen-hint" aria-hidden="true">Scrolls sideways</p>{caption_html(manifest, entry, release)}</figure>'
    )


def window(figure_html, title, tag, pal, extra_class=""):
    """The window chrome (the dots, a title and an optional tag) around a screen."""
    classes = ("hm-window screen-window" + (" is-auto" if pal == "auto" else "") + (" " + extra_class if extra_class else ""))
    tag_html = f'<span class="hm-window-tag">{html.escape(tag)}</span>' if tag else ""
    return (
        f'<div class="{html.escape(classes, quote=True)}" data-pal="{pal}">'
        '<div class="hm-window-bar"><span class="hm-window-dots" aria-hidden="true"><i></i><i></i><i></i></span>'
        f'<span class="hm-window-title">{html.escape(title)}</span>{tag_html}</div>{figure_html}</div>'
    )


def resolve(text, release, root=ROOT, manifest=None):
    """Turn {{screen:ID|pal=dark|class=..}} and {{window:ID|..}} in a page source into HTML."""
    manifest = manifest or load_manifest(root)
    seen = {}

    def one(match):
        kind, screen_id, options = match[1], match[2], match[3]
        opts = dict(item.split("=", 1) for item in options.split("|") if item)
        unknown = set(opts) - {"pal", "class"}
        if unknown:
            raise SystemExit(f"{{{{{kind}:{screen_id}}}}}: unknown option {sorted(unknown)[0]}")
        pal = opts.get("pal", "auto")
        seen[screen_id] = seen.get(screen_id, 0) + 1
        uid = screen_id if seen[screen_id] == 1 else f"{screen_id}-{seen[screen_id]}"
        try:
            entry = entry_of(manifest, screen_id)
        except KeyError:
            raise SystemExit(f"{{{{{kind}:{screen_id}}}}} has no entry in the screens manifest")
        if kind == "screen":
            return screen_fragment(screen_id, pal, root, manifest, release, uid, opts.get("class", ""))
        figure = screen_fragment(screen_id, pal, root, manifest, release, uid)
        return window(figure, " · ".join(entry["shown"]), entry.get("tag"), pal, opts.get("class", ""))

    out = TOKEN.sub(one, text)
    if "{{screen:" in out or "{{window:" in out:
        raise SystemExit("a screen placeholder was left unresolved")
    return out


# ---------------------------------------------------------------- stylesheet

def palette_css():
    """The colours of the screens, written from the palettes of render.py so they cannot drift."""
    def block(selector, name):
        bg, fg, selection, colors = PALETTES[name]
        lines = [f"{selector} {{", f"  --sc-bg: {bg}; --sc-fg: {fg}; --sc-sel: {selection};"]
        for i in range(0, 16, 4):
            lines.append("  " + " ".join(f"--sc-{n}: {colors[n]};" for n in range(i, i + 4)))
        lines.append("}")
        return "\n".join(lines)

    both = ("{s}[data-pal=\"{p}\"]").format
    out = ["/* screens: colours come from scripts/capture/render.py */",
           block(".screen, .screen-window", "light"),
           block(both(s=".screen", p="dark") + ", " + both(s=".screen-window", p="dark"), "dark"),
           "@media (prefers-color-scheme: dark) {",
           block(':root:not([data-theme="light"]) .screen[data-pal="auto"], '
                 ':root:not([data-theme="light"]) .screen-window[data-pal="auto"]', "dark"),
           "}",
           block(':root[data-theme="dark"] .screen[data-pal="auto"], :root[data-theme="dark"] .screen-window[data-pal="auto"]', "dark"),
           ".screen-svg text { fill: var(--sc-fg); }",
           ".screen-svg .kb { fill: var(--sc-bg); }",
           ".screen-svg .ks { fill: var(--sc-sel); }",
           ".screen-svg .sc-bg { fill: var(--sc-bg); }",
           ".screen-svg .sc-sel { fill: var(--sc-sel); }",
           ".screen-svg .gf { fill: var(--sc-fg); }",
           ".screen-svg .b { font-weight: 700; }",
           ".screen-svg .d { opacity: .76; }"]
    out.append(" ".join(f".screen-svg text.k{n} {{ fill: var(--sc-{n}); }}" for n in range(16)))
    out.append(" ".join(f".screen-svg rect.g{n} {{ fill: var(--sc-{n}); }}" for n in range(16)))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- checks

def contrast(a, b):
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    def luminance(color):
        r, g, bl = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(bl)

    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def page_sources(root):
    root = Path(root)
    files = sorted((root / "src" / "pages").glob("*.html")) + sorted((root / "src" / "partials").glob("*.html"))
    files += sorted((root / "src" / "docs").rglob("*.md"))
    return files


def built_pages(out_dir):
    return sorted(Path(out_dir).rglob("*.html")) if out_dir else []


def legacy_list(root):
    path = Path(root) / LEGACY_FILE
    if not path.is_file():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")}


def term_blocks(text):
    """(start line, body lines, options) of every ```term block of a docs source."""
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        match = re.match(r"^```term\s*(.*)$", lines[i])
        if match:
            body = []
            start = i + 1
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            yield start, body, dict(re.findall(r'(\w+)="([^"]*)"', match[1]))
        i += 1


PROMPT = re.compile(r"^(?:\{(?:hi|ox|dim|b):)?(?:agent)?\$\}? ")


def typed_terminal(body):
    """True when a line is a typed prompt, plain or in the {hi:$} markup of the docs."""
    return any(PROMPT.match(line) for line in body)


def retired_in(text):
    found = set()
    for value in re.findall(r'class="([^"]*)"', text):
        for token in value.split():
            for name in RETIRED_CLASSES:
                if token == name or token.startswith(name + "-"):
                    found.add(token)
    return sorted(found)


def verify(root=ROOT, out_dir=None, quiet=False):
    """The checks of the contract. Returns a list of messages; an empty list means all passed."""
    root = Path(root)
    messages = []
    manifest_path = root / "src" / "captures" / "screens" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {"screens": []}
    legacy = legacy_list(root)
    legacy_panels = 0
    cap_entries = {entry.get("id"): entry for entry in manifest.get("captures", [])}

    def rel(path):
        return path.relative_to(root).as_posix() if root in path.parents else str(path)

    if legacy:
        messages.append(f"{LEGACY_FILE}: must be empty (still lists {', '.join(sorted(legacy))})")

    # e. every manifest entry names its binaries
    for entry in manifest.get("screens", []):
        binaries = binaries_of(manifest, entry)
        label = f"manifest entry {entry.get('id')!r}"
        if not str(binaries.get("core_commit") or "").strip():
            messages.append(f"{label}: core_commit is empty")
        if not str(binaries.get("version") or "").strip():
            messages.append(f"{label}: version is empty")
        sha = binaries.get("sha256")
        if not isinstance(sha, dict) or not sha or not all(str(v).strip() for v in sha.values()):
            messages.append(f"{label}: sha256 is empty")

    for entry in manifest.get("captures", []):
        binaries = binaries_of(manifest, entry)
        label = f"manifest entry {entry.get('id')!r}"
        if not str(entry.get("core_commit") or binaries.get("core_commit") or "").strip():
            messages.append(f"{label}: core_commit is empty")
        if not str(entry.get("version") or binaries.get("version") or "").strip():
            messages.append(f"{label}: version is empty")
        sha = binaries.get("sha256")
        if not isinstance(sha, dict) or not sha or not all(str(v).strip() for v in sha.values()):
            messages.append(f"{label}: sha256 is empty")
        cap_file = manifest_path.parent / entry.get("file", "")
        if not entry.get("file") or not cap_file.is_file():
            messages.append(f"{label}: capture file is missing")
        elif entry.get("sha256") and hashlib.sha256(cap_file.read_bytes()).hexdigest() != entry["sha256"]:
            messages.append(f"{label}: capture file sha256 does not match manifest")

    for path in page_sources(root):
        text = path.read_text(encoding="utf-8")
        name = rel(path)
        # a. retired panels
        for token in retired_in(text):
            messages.append(f"{name}: uses the retired panel class {token}")
        # d. screens and text captures exist in the manifest
        for match in TOKEN.finditer(text):
            screen_id = match[2]
            entry = next((e for e in manifest.get("screens", []) if e.get("id") == screen_id), None)
            if entry is None:
                messages.append(f"{name}: {{{{{match[1]}:{screen_id}}}}} has no entry in the screens manifest")
            elif not (manifest_path.parent / entry.get("cast", "")).is_file():
                messages.append(f"{name}: screen {screen_id} has no recording")
        for match in CAP_TOKEN.finditer(text):
            cap_name = match[1]
            cap_id = f"cap:{cap_name}"
            if cap_id not in cap_entries:
                messages.append(f"{name}: {{{{cap:{cap_name}}}}} has no entry ({cap_id}) in the screens manifest")
            elif not (root / "src" / "captures" / f"{cap_name}.txt").is_file():
                messages.append(f"{name}: capture {cap_name} has no text file")
        if path.suffix == ".html":
            # b. terminal panels in pages hold placeholders only
            for body in re.findall(r'<pre class="term-body[^"]*"[^>]*>(.*?)</pre>', text, re.S):
                stripped = body.strip()
                if not stripped or stripped.startswith("{") and not stripped.startswith("{{"):
                    continue
                if re.fullmatch(r"(?:\{\{(?:cap|screen):[^}]+\}\}\s*)+", stripped):
                    continue
                legacy_panels += 1
                messages.append(f"{name}: a terminal panel holds typed text, not a recorded screen")
        else:
            # c. docs panels with a typed command and typed output, and d. cap= manifest check
            for start, body, opts in term_blocks(text):
                cap_name = opts.get("cap")
                if cap_name:
                    cap_id = f"cap:{cap_name}"
                    if cap_id not in cap_entries:
                        messages.append(f"{name}:{start}: cap={cap_name!r} has no entry ({cap_id}) in the screens manifest")
                    elif not (root / "src" / "captures" / f"{cap_name}.txt").is_file():
                        messages.append(f"{name}:{start}: capture {cap_name} has no text file")
                    continue
                if not typed_terminal(body):
                    continue
                legacy_panels += 1
                messages.append(f"{name}:{start}: a terminal block with a typed command and typed output")

    # f. built figures
    for path in built_pages(out_dir):
        text = path.read_text(encoding="utf-8")
        name = rel(path)
        for token in retired_in(text):
            messages.append(f"{name}: built page uses the retired panel class {token}")
        for figure in re.findall(r'<figure class="screen[ "].*?</figure>', text, re.S):
            checks = (("data-screen=", "data-screen"), (r'<svg [^>]*\bwidth="\d+"', "width"),
                      (r'<svg [^>]*\bheight="\d+"', "height"), ("<title ", "title"), ("<desc ", "desc"))
            for pattern, label in checks:
                if not re.search(pattern, figure):
                    messages.append(f"{name}: a screen figure has no {label}")
    if not quiet:
        print(f"legacy panels: {legacy_panels}")
    return messages
