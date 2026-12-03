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

    def test_reload_descriptions_put_a_version_next_to_the_restart_claim(self):
        routes = ("index.html", "docs/commands/overview/index.html",
                  "docs/commands/start-stop-restart/index.html", "docs/getting-started/first-app/index.html",
                  "docs/configuration/restarts/index.html", "docs/compare/oxidepm-and-pm2/index.html")
        for route in routes:
            with self.subTest(route=route):
                text = (self.out / route).read_text()
                self.assertIn("0.4.0 and 0.5.0-rc.4", text)
                self.assertNotRegex(text.lower(), r"zero[- ]downtime|uninterrupted service")
        notes = (self.out / "docs/configuration/restarts.md").read_text()
        for detail in ("Development", "at least two running", "external router", "drain_cmd",
                       "ready_cmd", "falls back to a restart"):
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

    def test_release_defaults_stay_on_the_intended_builds(self):
        page = (self.out / "index.html").read_text()
        self.assertIn("Installs 0.4.0", page)
        self.assertIn("Linux (x86_64 and aarch64, glibc)", page)
        install_versions = set(re.findall(r"oxidepm update --version ([0-9.]+(?:-rc\.[0-9]+)?)",
                                          (self.out / "llms-full.txt").read_text()))
        self.assertEqual(install_versions, {"0.4.0", "0.5.0-rc.4"})
