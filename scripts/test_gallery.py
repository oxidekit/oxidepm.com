import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from build import ROOT


class Gallery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name)
        subprocess.run([sys.executable, ROOT / "scripts/build.py", "--out", cls.out],
                       check=True, capture_output=True, text=True)

    def test_gallery_in_desktop_and_mobile_navigation(self):
        home = (self.out / "index.html").read_text()
        links = re.findall(r'<a href="/ui/"[^>]*>UI</a>', home)
        self.assertEqual(len(links), 2)
        self.assertTrue((self.out / "ui/index.html").is_file())

    def test_gallery_uses_recorded_frames_and_names_their_sources(self):
        page = (self.out / "ui/index.html").read_text()
        self.assertEqual(re.findall(r'data-screen="([^"]+)"', page),
                         ["tui-processes", "tui-logs", "tui-narrow", "status-table", "hold-status"])
        for cast in ("screens/tui-processes", "rec/tui", "screens/tui-narrow",
                     "screens/status-table", "screens/hold-status"):
            self.assertIn(f'href="/assets/{cast}.cast"', page)
        for label in ("from oxidepm 0.6.0", "6cb35d97", "44cc9f3e", 'href="/demos/#top"',
                      "serves the browser dashboard", "Approvals stay in the terminal"):
            self.assertIn(label, page)
        for label in ("development build", "new in 0.5.0", "new in 0.6.0", "Development preview"):
            self.assertNotIn(label, page)
        self.assertNotIn("<img", page)
