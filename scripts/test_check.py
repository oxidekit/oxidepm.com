import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from check import ROOT


class SiteChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.page = self.out / "index.html"
        self.page.write_text("""<!doctype html><html lang="en"><head>
<title>Test page</title><meta name="description" content="A description of this page that is long enough to use as search metadata.">
<meta name="viewport" content="width=device-width">
<meta property="og:url" content="https://oxidepm.com/">
<link rel="canonical" href="https://oxidepm.com/">
</head><body><main id="main"><h1>Test page</h1></main></body></html>""")
        (self.out / "sitemap.xml").write_text(
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            '<url><loc>https://oxidepm.com/</loc><lastmod>2026-01-01</lastmod></url></urlset>'
        )

    def check_finding(self, markup, finding):
        html = self.page.read_text().replace("</main>", markup + "</main>")
        self.page.write_text(html)
        result = subprocess.run([sys.executable, ROOT / "scripts/check.py", self.out],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(finding, result.stderr)

    def test_broken_fragment(self):
        self.check_finding('<a href="/?mode=short#missing">Read</a>', "missing fragment")

    def test_external_script(self):
        self.check_finding('<script defer src="//example.org/script.js"></script>', "external resource")

    def test_external_css_url(self):
        self.check_finding('<style>p { background: url("https://example.org/bg.png"); }</style>',
                           "external resource")

    def test_external_deferred_resource(self):
        self.check_finding('<link rel="preload" href="https://example.org/a.js" as="script">',
                           "external resource")

    def test_missing_image_alt(self):
        self.check_finding('<img src="/favicon.svg">', "missing alt")

    def test_duplicate_id(self):
        self.check_finding('<h2 id="main">Duplicate</h2>', "duplicate id")

    def test_heading_skip(self):
        self.check_finding('<h3>Skipped</h3>', "heading level")

    def test_unbalanced_markup(self):
        self.check_finding('<div><span></div>', "unbalanced")

    def test_unresolved_token(self):
        self.check_finding('<p>{{missing}}</p>', "unfilled placeholder")

    def test_export_link_resolves_its_fragment(self):
        (self.out / "llms.txt").write_text("[Read](https://oxidepm.com/#absent)")
        self.check_finding("", "llms.txt: links: missing fragment")

    def test_stale_route(self):
        stale = self.out / "stale"
        stale.mkdir()
        (stale / "index.html").write_text(
            self.page.read_text().replace('https://oxidepm.com/', 'https://oxidepm.com/stale/')
        )
        self.check_finding("", "missing from sitemap")


class PreviewChecks(unittest.TestCase):
    def test_refuses_site_root(self):
        result = subprocess.run([ROOT / "scripts/preview.sh", "--out", ROOT],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("site checkout", result.stderr)

    def test_refuses_busy_port_before_creating_output(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            out = Path(tmp) / "preview"
            result = subprocess.run([ROOT / "scripts/preview.sh", "--out", out, str(port)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(f"127.0.0.1:{port}", result.stderr)
            self.assertFalse(out.exists())

    def test_refuses_an_unrelated_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            existing = out / "keep.txt"
            existing.write_text("Keep")
            result = subprocess.run([ROOT / "scripts/preview.sh", "--out", out],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("dedicated preview directory", result.stderr)
            self.assertEqual(existing.read_text(), "Keep")
