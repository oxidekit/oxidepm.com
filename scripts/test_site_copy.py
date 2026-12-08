import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import build
import check


class SiteCopy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name)
        subprocess.run([sys.executable, build.ROOT / "scripts/build.py", "--out", cls.out],
                       check=True, capture_output=True, text=True)

    def test_reload_descriptions_cover_rolling_reload(self):
        routes = ("index.html", "docs/commands/overview/index.html",
                  "docs/commands/start-stop-restart/index.html", "docs/getting-started/first-app/index.html",
                  "docs/configuration/restarts/index.html", "docs/compare/oxidepm-and-pm2/index.html")
        for route in routes:
            with self.subTest(route=route):
                text = (self.out / route).read_text()
                self.assertIn("cluster instances one at a time", text)
                self.assertNotRegex(text.lower(), r"zero[- ]downtime|uninterrupted service")
        notes = (self.out / "docs/configuration/restarts.md").read_text()
        for detail in ("In 0.4.0", "In 0.5.0", "at least two running", "external router",
                       "drain_cmd", "ready_cmd", "falls back to a restart"):
            self.assertIn(detail, notes)

    def test_security_summary_preserves_the_actual_boundary(self):
        page = (self.out / "security/index.html").read_text()
        for detail in ("same Linux UID", "restricts unix connect", "literal environment values",
                       "before execution", "/docs/ai-safety/audit-log/#written-before-it-runs"):
            self.assertIn(detail, page)
        self.assertNotIn("Everything an AI or an adapter asks for is recorded", page)
        self.assertNotIn("same policy, audit log and rate limits as everyone else", page)

    def test_exported_links_keep_working_after_heading_changes(self):
        for name in ("llms.txt", "llms-full.txt"):
            with self.subTest(name=name):
                text = (self.out / name).read_text()
                self.assertIn("/security/#audit", text)
                self.assertIn("/docs/ai-safety/agent-connections/", text)
        self.assertEqual(check.check(self.out), [])

    def test_positioning_is_consistent_across_site_exports(self):
        phrase = "for humans and AI agents to operate infrastructure together"
        page = (self.out / "index.html").read_text()
        self.assertIn(phrase, re.search(r'<meta name="description" content="([^"]+)"', page)[1])
        self.assertIn(phrase, page[page.index("<footer"):])
        for name in ("llms.txt", "llms-full.txt"):
            self.assertIn(phrase, (self.out / name).read_text())

    def test_release_defaults_to_the_current_final_version(self):
        page = (self.out / "index.html").read_text()
        self.assertIn("Installs 0.5.0", page)
        self.assertIn("Linux (x86_64 and aarch64, glibc)", page)
        self.assertIn("0.4.0 was the last macOS release", page)
        # The pre-release is offered once, as an explicit opt-in on the upgrade page and its export.
        url = "https://github.com/oxidekit/oxidepm/releases/tag/v0.6.0-rc.1"
        opt_in = {
            "docs/getting-started/upgrade/index.html":
                f'<p>To try the <a href="{url}">signed pre-release</a>, '
                "run <code>oxidepm update --version 0.6.0-rc.1</code>.</p>",
            "llms-full.txt": f"To try the [signed pre-release]({url}), run `oxidepm update --version 0.6.0-rc.1`.",
        }
        texts = {}
        for route in ("index.html", "demos/index.html", "docs/getting-started/upgrade/index.html", "llms-full.txt"):
            with self.subTest(route=route):
                text = (self.out / route).read_text()
                if route in opt_in:
                    self.assertEqual(text.count(opt_in[route]), 1)
                    text = text.replace(opt_in[route], "")
                self.assertNotIn("pre-release", text)
                texts[route] = text
        install_versions = set(re.findall(r"oxidepm update --version ([0-9.]+(?:-rc\.[0-9]+)?)",
                                          texts["llms-full.txt"]))
        self.assertEqual(install_versions, {"0.5.0"})
        for name in ("install.sh", "index.html"):
            self.assertNotIn("0.6.0", (self.out / name).read_text())
