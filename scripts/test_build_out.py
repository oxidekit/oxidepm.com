import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from build import ROOT


class BuildOutput(unittest.TestCase):
    def test_private_build_replaces_demos_and_keeps_checkout_files(self):
        original = (ROOT / "demos/index.html").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "demos").mkdir()
            stale = out / "demos/stale.html"
            stale.write_text("Stale page")
            subprocess.run([sys.executable, ROOT / "scripts/build.py", "--out", out],
                           check=True, capture_output=True, text=True)
            self.assertFalse(stale.exists())
            for rel in ("index.html", "install.sh", "assets/site.css",
                        "assets/fonts/barlow-latin-400-normal.woff2", "demos/index.html"):
                self.assertTrue((out / rel).is_file(), rel)
            self.assertEqual((out / "install.sh").read_bytes(), (ROOT / "install.sh").read_bytes())
            self.assertEqual((ROOT / "demos/index.html").read_bytes(), original)
