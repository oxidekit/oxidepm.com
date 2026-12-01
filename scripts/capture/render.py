"""Replay the terminal sequences used by the demo and render the screen as SVG."""

import argparse
from html import escape
import json
from pathlib import Path
import re
import unicodedata
from dataclasses import dataclass, replace

# Keep incomplete escape sequences until the next asciicast event.
SEQUENCE = re.compile(r"\x1b(?:\[([0-?]*)([ -/]*)([@-~])|\][^\x07\x1b]*(?:\x07|\x1b\\)|[^\[\]])")
PALETTES = {
    "light": ("#e9e9ea", "#1d1f20", "#d4d4d7", (
        "#1d1f20", "#9e3333", "#236442", "#79501d", "#416180", "#754776", "#27646c", "#424244",
        "#5d5d60", "#9e3333", "#236442", "#79501d", "#416180", "#754776", "#27646c", "#2b2b2d",
    )),
    "dark": ("#1a2733", "#e7e7ea", "#2c455d", (
        "#141618", "#e68383", "#91d2ad", "#e5bd7f", "#94bce3", "#cf9dd6", "#8ad4dc", "#e7e7ea",
        "#9fb0c2", "#f4a0a0", "#a5e4bf", "#f3d398", "#b5d9fd", "#dfb3e6", "#a6e4e9", "#ffffff",
    )),
}
CAPTION = "Recorded from a real run"
SESSION_LINK = "https://github.com/oxidekit/oxidepm.com/blob/main/scripts/capture/session.sh"


@dataclass(frozen=True)
class Style:
    fg: int | str | None = None
    bg: int | str | None = None
    bold: bool = False
    dim: bool = False
    reverse: bool = False


PLAIN = Style()
BLANK = (" ", PLAIN)


class Screen:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.rows = [self.blank_row() for _ in range(height)]
        self.x = self.y = 0
        self.saved = (0, 0)
        self.style = PLAIN
        self.normal_screen = None
        self.last_alternate = None
        self.pending = ""

    def blank_row(self):
        return [BLANK] * self.width

    def snapshot(self):
        return tuple(tuple(row) for row in self.rows)

    def text(self):
        return "\n".join("".join(char for char, _ in row) for row in self.rows)

    def linefeed(self):
        if self.y == self.height - 1:
            self.rows.pop(0)
            self.rows.append(self.blank_row())
        else:
            self.y += 1

    def put(self, char):
        if unicodedata.combining(char) and self.x:
            px = self.x - 1
            if self.rows[self.y][px][0] == "" and px:
                px -= 1
            previous, style = self.rows[self.y][px]
            self.rows[self.y][px] = (previous + char, style)
            return
        width = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if self.x + width > self.width:
            self.x = 0
            self.linefeed()
        self.rows[self.y][self.x] = (char, self.style)
        if width == 2:
            self.rows[self.y][self.x + 1] = ("", self.style)
        self.x += width

    def feed(self, data):
        data = self.pending + data
        self.pending = ""
        i = 0
        while i < len(data):
            char = data[i]
            if char == "\x1b":
                match = SEQUENCE.match(data, i)
                if not match:
                    self.pending = data[i:]
                    return
                if match[1] is not None:
                    self.csi(match[1], match[3])
                elif match[0] == "\x1b7":
                    self.saved = self.x, self.y
                elif match[0] == "\x1b8":
                    self.x, self.y = self.saved
                i = match.end()
                continue
            if char == "\r":
                self.x = 0
            elif char in "\n\v\f":
                self.linefeed()
            elif char == "\b":
                self.x = max(0, self.x - 1)
            elif char == "\t":
                self.x = min(self.width - 1, (self.x // 8 + 1) * 8)
            elif char >= " " and char != "\x7f" and not 0x80 <= ord(char) <= 0x9f:
                self.put(char)
            i += 1

    def csi(self, params, action):
        if params.startswith("?"):
            if params == "?1049" and action == "h" and self.normal_screen is None:
                self.normal_screen = self.rows, self.x, self.y
                self.rows = [self.blank_row() for _ in self.rows]
                self.x = self.y = 0
            elif params == "?1049" and action == "l" and self.normal_screen is not None:
                self.last_alternate = self.snapshot()
                self.rows, self.x, self.y = self.normal_screen
                self.normal_screen = None
            return
        if any(char not in "0123456789;" for char in params):
            return
        numbers = [int(item or "0") for item in params.split(";")]
        amount = numbers[0] or 1
        if action in ("H", "f"):
            row, col = (numbers + [0])[:2]
            self.y = min(self.height - 1, max(0, row - 1))
            self.x = min(self.width - 1, max(0, col - 1))
        elif action == "G":
            self.x = min(self.width - 1, amount - 1)
        elif action == "d":
            self.y = min(self.height - 1, amount - 1)
        elif action in "ABCD":
            dx, dy = {"A": (0, -1), "B": (0, 1), "C": (1, 0), "D": (-1, 0)}[action]
            self.x = min(self.width - 1, max(0, self.x + dx * amount))
            self.y = min(self.height - 1, max(0, self.y + dy * amount))
        elif action in "JKX":
            self.erase(action, numbers[0], amount)
        elif action == "m":
            self.sgr(numbers)
        elif action == "s":
            self.saved = self.x, self.y
        elif action == "u":
            self.x, self.y = self.saved

    def erase(self, action, mode, amount):
        if action == "J" and mode == 3:  # The renderer retains only the visible screen.
            return
        col = min(self.x, self.width - 1)
        if action == "X":
            start, end = col, min(self.width, col + amount)
        else:
            start = col if mode == 0 else 0
            end = col + 1 if mode == 1 else self.width
        self.rows[self.y][start:end] = [(" ", self.style)] * (end - start)
        if action == "J":
            if mode in (1, 2):
                self.rows[:self.y] = [self.blank_row() for _ in range(self.y)]
            if mode in (0, 2):
                self.rows[self.y + 1:] = [self.blank_row() for _ in self.rows[self.y + 1:]]

    def sgr(self, numbers):
        i = 0
        while i < len(numbers):
            code = numbers[i]
            i += 1
            if code == 0:
                self.style = PLAIN
            elif code in (1, 2, 7, 22, 27):
                updates = {1: {"bold": True}, 2: {"dim": True}, 7: {"reverse": True},
                           22: {"bold": False, "dim": False}, 27: {"reverse": False}}
                self.style = replace(self.style, **updates[code])
            elif code in (38, 48) and i < len(numbers):
                kind = numbers[i]
                i += 1
                if kind == 5 and i < len(numbers):
                    self.set_color(code, numbers[i])
                    i += 1
                elif kind == 2 and i + 2 < len(numbers):
                    self.set_color(code, "#" + "".join(f"{n % 256:02x}" for n in numbers[i:i + 3]))
                    i += 3
            elif 30 <= code <= 37 or 40 <= code <= 47:
                self.set_color(code, code % 10)
            elif 90 <= code <= 97 or 100 <= code <= 107:
                self.set_color(code, 8 + code % 10)
            elif code in (39, 49):
                self.set_color(code, None)

    def set_color(self, code, color):
        foreground = code < 40 or 90 <= code <= 97
        self.style = replace(self.style, **{"fg" if foreground else "bg": color})


def color(value, default, palette):
    if value is None:
        return default
    if isinstance(value, str):
        return value
    if value < 16:
        return palette[value]
    if value < 232:
        index = value - 16
        levels = (0, 95, 135, 175, 215, 255)
        return "#" + "".join(f"{levels[digit % 6]:02x}" for digit in (index // 36, index // 6, index))
    gray = 8 + 10 * min(23, value - 232)
    return "#" + f"{gray:02x}" * 3


def frames(header, events):
    screen = Screen(header["width"], header["height"])
    alternate = header.get("screen") == "alternate"
    snapshots = [(0.0, screen.snapshot())]
    for timestamp, kind, data in events:
        if kind != "o":
            continue
        screen.feed(data)
        if alternate and screen.last_alternate is not None:
            snapshot = screen.last_alternate
        else:
            snapshot = screen.snapshot()
        if snapshot == snapshots[-1][1]:
            continue
        # Merge writes within one display frame. Keep raw event times in the cast.
        if timestamp - snapshots[-1][0] < 0.035:
            snapshots[-1] = (snapshots[-1][0], snapshot)
        else:
            snapshots.append((timestamp, snapshot))
    if alternate and screen.last_alternate is None:
        raise ValueError("Recording never left an alternate terminal screen")
    return snapshots


def transcript_text(snapshot):
    """The text of one frame, trailing spaces and blank rows removed."""
    lines = ["".join(cell[0] for cell in row).rstrip() for row in snapshot]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def svg(header, snapshots, theme, animate=False):
    bg, fg, selection, palette = PALETTES[theme]
    width, height = 24 + header["width"] * 8, 46 + header["height"] * 17
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        'role="img" aria-labelledby="title desc caption">',
        f'<title id="title">{escape(header["title"])}</title>',
        f'<desc id="desc">{escape(transcript_text(snapshots[-1][1]), quote=False)}</desc>',
        '<style>text{font-family:ui-monospace,"DejaVu Sans Mono",monospace;font-size:13px;'
        'font-variant-ligatures:none;white-space:pre}.still{display:none}'
        '@media(prefers-reduced-motion:reduce){.playback{display:none}.still{display:inline}}</style>',
        f'<rect width="{width}" height="{height}" rx="8" fill="{bg}"/>',
    ]

    def compose(snapshot):
        for row_num, row in enumerate(snapshot):
            col = 0
            top = 10 + row_num * 17
            while col < len(row):
                start = col
                style = row[start][1]
                while col < len(row) and row[col][1] == style:
                    col += 1
                text = "".join(cell[0] for cell in row[start:col]).rstrip()
                ink = color(style.fg, fg, palette)
                paper = selection if style.bg == 8 else color(style.bg, bg, palette)
                if style.reverse:
                    ink, paper = paper, ink
                x = 12 + start * 8
                if paper != bg:
                    out.append(f'<rect x="{x}" y="{top}" width="{(col - start) * 8}" height="17" fill="{paper}"/>')
                if text:
                    weight = ' font-weight="700"' if style.bold else ""
                    opacity = ' opacity="0.76"' if style.dim else ""
                    cells = sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
                                for c in text if not unicodedata.combining(c))
                    out.append(f'<text x="{x}" y="{top + 13}" fill="{ink}"{weight}{opacity} '
                               f'textLength="{cells * 8}" lengthAdjust="spacingAndGlyphs" '
                               f'xml:space="preserve">{escape(text, quote=False)}</text>')

    if animate:
        out.append('<g class="playback">')
        for i, (start, snapshot) in enumerate(snapshots):
            out.append('<g visibility="hidden">')
            end = snapshots[i + 1][0] if i + 1 < len(snapshots) else None
            duration = f' dur="{end - start:.6f}s"' if end is not None else ' fill="freeze"'
            out.append(f'<set attributeName="visibility" to="visible" begin="{start:.6f}s"{duration}/>')
            compose(snapshot)
            out.append("</g>")
        out.extend(['</g>', '<g class="still">'])
    compose(snapshots[-1][1])
    if animate:
        out.append("</g>")
    out.extend([
        f'<a href="{escape(header["session_script"], quote=True)}">'
        f'<text id="caption" x="12" y="{height - 13}" fill="{fg}">'
        f'{escape(header["caption"])} · Session script</text></a>',
        "</svg>",
    ])
    return "\n".join(out) + "\n"


def trim(header, snapshots):
    """Drop the blank rows at the bottom that no frame ever uses, keeping one spare row."""
    used = 0
    for _, snapshot in snapshots:
        for row_num, row in enumerate(snapshot):
            if any(cell[0].strip() for cell in row):
                used = max(used, row_num + 1)
    rows = min(header["height"], used + 1)
    return dict(header, height=rows), [(t, snapshot[:rows]) for t, snapshot in snapshots]


def render_cast(cast):
    with cast.open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
        snapshots = frames(header, (json.loads(line) for line in stream))
    header, snapshots = trim(header, snapshots)
    for theme in PALETTES:
        for animated in (False, True):
            suffix = "-animated" if animated else ""
            target = cast.with_name(f"{cast.stem}-{theme}{suffix}.svg")
            target.write_text(svg(header, snapshots, theme, animated), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cast", type=Path)
    render_cast(parser.parse_args().cast)
