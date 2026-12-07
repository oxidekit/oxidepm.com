#!/usr/bin/env python3
"""Check a built site without making network requests."""

import re
import sys
from collections import Counter
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

import benchmarks
import build
import screens

ROOT = build.ROOT
ORIGIN = urlsplit(build.SITE)
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
SIZE_LIMIT = 2 * 1024 * 1024
TRACKERS = ("google-analytics", "gtag(", "plausible", "fbq(")
CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})(?:\r\n|[ \t\n\r\f])?|([^\r\n\f])|\r\n|[\r\n\f])")
CSS_STRING = r""" "([^"]*)"|'([^']*)' """.strip()
CSS_URL = re.compile(
    r"\burl\(\s*(?:" + CSS_STRING + r"|([^\s)]*))\s*\)"
    r"|@import\s*(?:" + CSS_STRING + r")", re.I
)


def css_urls(css):
    """Extract URLs from the stylesheet forms used by the site, including imports."""
    def decode(match):
        if not match[1]:
            return match[2] or ""
        codepoint = int(match[1], 16)
        return chr(codepoint) if 0 < codepoint <= 0x10ffff else "\ufffd"

    css = CSS_ESCAPE.sub(decode, re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    for match in CSS_URL.finditer(css):
        yield next(value for value in match.groups() if value is not None)


def route(path):
    if path.name == "index.html":
        parent = path.parent.as_posix()
        return "/" if parent == "." else f"/{parent}/"
    return "/" + path.as_posix()


class Page(HTMLParser):
    def __init__(self, path, html):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.stack = []
        self.ids = set()
        self.tags = Counter()
        self.headings = []
        self.meta = {}
        self.canonical = []
        self.urls = []
        self.issues = []
        self.title = ""
        self.feed(html)
        self.close()
        if self.stack:
            self.issue("shape", f"unbalanced markup, unclosed <{self.stack[-1][0]}>")
        for tag in ("html", "head", "body", "main", "title"):
            if self.tags[tag] != 1:
                self.issue("shape", f"expected one <{tag}>")
        if self.tags["doctype"] != 1:
            self.issue("shape", "expected an HTML doctype")
        if self.headings.count(1) != 1 or self.headings[:1] != [1]:
            self.issue("headings", "expected one <h1> before other headings in main")
        if any(b > a + 1 for a, b in zip(self.headings, self.headings[1:])):
            self.issue("headings", "skipped heading level")
        if re.search(r"\{\{[a-z_][a-z0-9_:-]*(?:\|[^{}]*)?\}\}", html, re.I):
            self.issue("template", "unfilled placeholder")
        self.verify_metadata()

    def issue(self, rule, detail):
        self.issues.append(f"{self.path}: {rule}: {detail}")

    def handle_decl(self, decl):
        if decl.casefold() == "doctype html":
            self.tags["doctype"] += 1

    def handle_data(self, data):
        if not self.stack:
            return
        if self.stack[-1][0] == "title" and self.in_tag("head"):
            self.title += data
        if self.stack[-1][0] == "style":
            self.urls.extend((url, True) for url in css_urls(data))
        if self.stack[-1][0] in {"script", "style"} and any(
                tracker in data.casefold() for tracker in TRACKERS):
            self.issue("resources", "tracking code")

    def in_tag(self, name):
        return any(tag == name for tag, _ in self.stack)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag != "title" or self.in_tag("head"):
            self.tags[tag] += 1
        rel = (attrs.get("rel") or "").lower().split()
        if tag == "html" and not attrs.get("lang"):
            self.issue("shape", "missing document language")
        if tag in {"base", "iframe", "object", "embed", "foreignobject"} or "srcdoc" in attrs:
            self.issue("resources", f"unsupported embedded content <{tag}>")
        if tag == "meta" and (attrs.get("http-equiv") or "").lower() == "refresh":
            self.issue("resources", "meta refresh")
        if tag == "meta" and self.in_tag("head"):
            key = attrs.get("name") or attrs.get("property")
            if key and key in self.meta:
                self.issue("metadata", f"duplicate {key}")
            if key:
                self.meta[key] = attrs.get("content") or ""
        if tag == "link" and "canonical" in rel and self.in_tag("head"):
            self.canonical.append(attrs.get("href"))
        if tag == "img" and ("alt" not in attrs or (
                not (attrs.get("alt") or "").strip() and attrs.get("role") not in {"presentation", "none"})):
            self.issue("accessibility", "missing alt text for image")
        id_value = attrs.get("id")
        if "id" in attrs:
            if not id_value or id_value in self.ids:
                self.issue("shape", f"empty or duplicate id {id_value!r}")
            self.ids.add(id_value)
        if self.in_tag("main") and re.fullmatch("h[1-6]", tag):
            self.headings.append(int(tag[1]))
        if tag == "th" and self.in_tag("thead") and attrs.get("scope") not in {"col", "colgroup", "row", "rowgroup"}:
            self.issue("accessibility", "table header needs a scope")
        if tag == "title" and self.stack and self.stack[-1][0] == "svg":
            self.stack[-1][1]["has-title"] = True
        for attr, value in attrs.items():
            if not value:
                continue
            if attr in {"href", "xlink:href", "src", "poster", "data", "action", "formaction"}:
                if tag == "link" and "canonical" in rel:
                    continue
                navigation = attr == "href" and (
                    tag in {"a", "area"} or (tag == "link" and set(rel) <= {"alternate", "prev", "next"})
                )
                self.urls.append((value, not navigation))
            if attr in {"srcset", "imagesrcset"}:
                for candidate in value.split(","):
                    if candidate.split():
                        self.urls.append((candidate.split()[0], True))
            if attr.startswith("data-") and attr.endswith(("-src", "-srcset", "-poster", "-href")):
                # URL-bearing data attributes can defer a request until after page load.
                for candidate in value.split(","):
                    if candidate.split():
                        self.urls.append((candidate.split()[0], True))
            if attr == "style" or self.in_tag("svg"):
                self.urls.extend((url, True) for url in css_urls(value))
        if tag not in VOID:
            self.stack.append((tag, attrs))

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1][0] != tag:
            self.issue("shape", f"unbalanced markup at </{tag}>")
            return
        _, attrs = self.stack.pop()
        if tag == "svg" and attrs.get("role") == "img" and "has-title" not in attrs:
            self.issue("accessibility", "SVG image needs a title")

    @property
    def noindex(self):
        return "noindex" in re.split(r"[,\s]+", self.meta.get("robots", ""))

    def verify_metadata(self):
        expected = build.SITE + route(self.path)
        if self.canonical != [expected] or self.meta.get("og:url") != expected:
            self.issue("metadata", f"canonical and og:url must match {expected}")
        title = self.title.strip()
        desc = self.meta.get("description", "").strip()
        if not 1 <= len(title) <= 70:
            self.issue("metadata", "title must be 1–70 characters")
        if not desc or (not self.noindex and not 70 <= len(desc) <= 165):
            self.issue("metadata", "description must be 70–165 characters on indexable pages")
        if not self.meta.get("viewport"):
            self.issue("metadata", "missing viewport")
        for key, value in (("og:title", title), ("twitter:title", title),
                           ("og:description", desc), ("twitter:description", desc)):
            if self.meta.get(key) != value:
                self.issue("metadata", f"{key} must match the page metadata")
        for prefix in ("og", "twitter"):
            image = self.meta.get(f"{prefix}:image", "")
            alt = self.meta.get(f"{prefix}:image:alt", "").strip()
            if image != build.IMAGE or not alt:
                self.issue("metadata", f"{prefix}:image must name the site preview with alt text")
            else:
                self.urls.append((image, False))


def resolve_url(out, path, url, resource, pages):
    url = url.strip()
    # Browsers normalize backslashes and strip tabs/newlines before parsing URLs.
    url = re.sub(r"[\t\r\n]", "", url).replace("\\", "/")
    try:
        given = urlsplit(url)
        if resource and (given.scheme or given.netloc or url.startswith("//")):
            return f"external resource {url!r}"
        if given.scheme in {"mailto", "tel"}:
            return None
        if not resource and given.scheme not in {"", "http", "https"}:
            return f"unsupported link {url!r}"
        target = urlsplit(urljoin(build.SITE + route(path), url))
        if target.netloc != ORIGIN.netloc:
            return None
        rel = Path(unquote(target.path).lstrip("/"))
        local = (out / rel).resolve()
    except (ValueError, OSError, RuntimeError):
        return f"invalid URL {url!r}"
    if not local.is_relative_to(out) or ".." in rel.parts:
        return f"URL escapes site output {url!r}"
    if local.is_dir():
        local /= "index.html"
    if not local.is_file():
        return f"missing file for {url!r}"
    dest = local.relative_to(out)
    if target.fragment and dest in pages and unquote(target.fragment) not in pages[dest].ids:
        return f"missing fragment in {url!r}"
    return None


def built_files(out):
    for item in sorted(out.iterdir()):
        if item.name.startswith(".") or item.name in {"README.md", "src", "scripts"}:
            continue
        if item.is_dir():
            yield from sorted(path for path in item.rglob("*") if path.is_file())
        elif item.is_file():
            yield item


def sitemap_problems(out, pages):
    path = out / "sitemap.xml"
    try:
        root = ElementTree.parse(path).getroot()
        if root.tag != SITEMAP_NS + "urlset":
            return ["sitemap.xml: sitemap: expected a urlset"]
        urls = []
        for item in root:
            location = item.findtext(SITEMAP_NS + "loc")
            modified = item.findtext(SITEMAP_NS + "lastmod")
            if item.tag != SITEMAP_NS + "url" or not location or not modified:
                return ["sitemap.xml: sitemap: expected loc and lastmod for each page"]
            if date.fromisoformat(modified).isoformat() != modified:
                return [f"sitemap.xml: sitemap: invalid date {modified!r}"]
            urls.append(location)
    except (OSError, ElementTree.ParseError, ValueError) as error:
        return [f"sitemap.xml: sitemap: {error}"]
    counts = Counter(urls)
    expected = {build.SITE + route(path) for path, page in pages.items() if not page.noindex}
    problems = [f"sitemap.xml: sitemap: {url} missing from sitemap" for url in sorted(expected - counts.keys())]
    problems += [f"sitemap.xml: sitemap: unexpected page {url}" for url in sorted(counts.keys() - expected)]
    problems += [f"sitemap.xml: sitemap: duplicate page {url}" for url in sorted(counts) if counts[url] > 1]
    return problems


def check(out):
    """Return diagnostics for a built site, in file order."""
    out = Path(out).resolve()
    if not out.is_dir():
        return [f"{out}: output: directory is missing"]
    files = list(built_files(out))
    pages = {path.relative_to(out): Page(path.relative_to(out), build.read(path))
             for path in files if path.suffix == ".html"}
    problems = [issue for page in pages.values() for issue in page.issues]
    for path in files:
        rel = path.relative_to(out)
        if path.stat().st_size > SIZE_LIMIT and rel != Path("og-image.png") and rel.parent != Path("assets/fonts"):
            problems.append(f"{rel}: size: exceeds {SIZE_LIMIT} bytes")
        if rel in pages:
            urls = pages[rel].urls
        elif path.suffix in {".css", ".js"}:
            content = build.read(path)
            if any(tracker in content.casefold() for tracker in TRACKERS):
                problems.append(f"{rel}: resources: tracking code")
            urls = [(url, True) for url in css_urls(content)] if path.suffix == ".css" else []
        elif path.suffix == ".md" or rel.name in {"llms.txt", "llms-full.txt"}:
            # Markdown exports use site-root or canonical URLs for links back to the docs.
            urls = [(url, False) for url in re.findall(r"\]\(([^)\s]+)\)", build.read(path))
                    if url.startswith(("/", build.SITE + "/"))]
        elif path.suffix == ".svg":
            try:
                svg = ElementTree.parse(path).getroot()
            except ElementTree.ParseError as error:
                problems.append(f"{rel}: shape: {error}")
                continue
            urls = []
            for element in svg.iter():
                tag = element.tag.rsplit("}", 1)[-1]
                if tag in {"script", "foreignObject"}:
                    problems.append(f"{rel}: resources: unsupported SVG element <{tag}>")
                if tag == "style":
                    urls.extend((url, True) for url in css_urls(element.text or ""))
                for attr, value in element.attrib.items():
                    if attr.rsplit("}", 1)[-1] in {"href", "src"}:
                        urls.append((value, tag != "a"))
                    urls.extend((url, True) for url in css_urls(value))
        else:
            continue
        for url, resource in dict.fromkeys(urls):
            issue = resolve_url(out, rel, url, resource, pages)
            if issue:
                problems.append(f"{rel}: {'resources' if resource else 'links'}: {issue}")
    if Path("index.html") not in pages:
        problems.append("index.html: output: missing home page")
    return problems + sitemap_problems(out, pages)


def install_commands(out):
    """Check pinned install commands across generated HTML and text."""
    allowed = [build.RELEASE_VERSION]
    if build.PRERELEASE_VERSION:
        allowed.append(build.PRERELEASE_VERSION)
    found = []
    for path in built_files(out):
        if path.suffix not in (".html", ".md", ".txt"):
            continue
        for version in re.findall(r"update --version\s+(?:<[^>]*>)*v?([0-9][0-9A-Za-z.-]*)", build.read(path)):
            if version not in allowed:
                found.append(f"{path.relative_to(out)}: install: 'update --version {version}' names an unsupported version (allowed: {', '.join(allowed)})")
    return found


def main(argv):
    if len(argv) > 1:
        raise SystemExit("usage: check.py [BUILT_DIR]")
    out = Path(argv[0]).resolve() if argv else ROOT
    problems = check(out)
    if out.is_dir():
        problems += (
            screens.verify(ROOT, out)
            + benchmarks.verify(ROOT, out, require_page=(out == ROOT))
            + install_commands(out)
        )
    for problem in problems[:20]:
        print("error: " + problem, file=sys.stderr)
    print(f"{len(problems)} problems" if problems else "ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
