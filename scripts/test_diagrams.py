import re
import tempfile
import unittest
from pathlib import Path

import build


class Diagrams(unittest.TestCase):
    def test_missing_diagram_fails(self):
        with self.assertRaisesRegex(SystemExit, "missing diagram"):
            build.resolve_diagrams("{{diagram:missing}}")

    def test_malformed_or_active_svg_fails(self):
        source = build.SRC / "diagrams/core-and-actors.svg"
        valid = source.read_text()
        cases = (
            (valid.replace("</svg>", ""), "malformed"),
            (valid.replace("</title>", "</title><script>inert test text</script>"), "unsupported"),
            (valid.replace("</svg>", '<image href="https://example.org/frame.png"/></svg>'), "unsupported"),
            (valid.replace("</svg>", '<text fill="red">Label</text></svg>'), "colour"),
            (valid.replace("</svg>", '<text id="title">Duplicate</text></svg>'), "duplicate"),
            (valid.replace('marker-end="url(#arrow)"', 'marker-end="url(#missing)"'), "marker"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.svg"
            for text, message in cases:
                with self.subTest(message=message):
                    path.write_text(text)
                    with self.assertRaisesRegex(SystemExit, message):
                        build.diagram_svg(path, "test")

    def test_repeated_diagrams_get_unique_ids_and_local_arrows(self):
        fragment = build.resolve_diagrams("{{diagram:core-and-actors}}" * 2)
        ids = re.findall(r'\bid="([^"]+)"', fragment)
        self.assertEqual(len(ids), 6)
        self.assertEqual(len(set(ids)), len(ids))
        for label in re.findall(r'aria-labelledby="([^"]+)"', fragment):
            self.assertTrue(set(label.split()) <= set(ids))
        for marker in re.findall(r'marker-end="url\(#([^)]+)\)"', fragment):
            self.assertIn(marker, ids)

    def test_all_figures_are_valid(self):
        paths = sorted((build.SRC / "diagrams").glob("*.svg"))
        self.assertEqual(len(paths), 3)
        for path in paths:
            with self.subTest(path=path):
                html = build.diagram_svg(path, path.stem)
                self.assertIn('role="img"', html)
                self.assertIn('width="520"', html)
                self.assertIn("<desc ", html)
