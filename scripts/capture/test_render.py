import unittest
from xml.etree import ElementTree

from render import CAPTION, SESSION_LINK, Screen, frames, svg, trim


class ScreenTests(unittest.TestCase):
    def test_scrolls_and_wraps_at_the_terminal_width(self):
        screen = Screen(4, 2)
        screen.feed("12345\r\nnext")
        self.assertEqual(screen.text(), "5   \nnext")

    def test_writes_styled_cells_at_cursor_after_a_split_escape(self):
        screen = Screen(6, 2)
        screen.feed("old\x1b[")
        screen.feed("2;3H\x1b[1;32mgo\x1b[0m")
        self.assertEqual(screen.text(), "old   \n  go  ")
        char, style = screen.rows[1][2]
        self.assertEqual((char, style.fg, style.bold), ("g", 2, True))

    def test_clearing_scrollback_preserves_the_visible_screen(self):
        screen = Screen(4, 2)
        screen.feed("keep\r\nme\x1b[3J")
        self.assertEqual(screen.text(), "keep\nme  ")

    def test_keeps_last_dashboard_frame_after_leaving_alternate_screen(self):
        header = {"width": 12, "height": 2, "screen": "alternate"}
        events = [(0.1, "o", "$ oxidepm"),
                  (0.2, "o", "\x1b[?1049hDashboard"),
                  (0.3, "o", "\x1b[?1049l\r\n$")]
        snapshots = frames(header, events)
        final_row = "".join(char for char, _ in snapshots[-1][1][0])
        self.assertEqual(final_row.rstrip(), "Dashboard")

    def test_rejects_a_dashboard_recording_without_an_alternate_screen(self):
        header = {"width": 12, "height": 2, "screen": "alternate"}
        with self.assertRaisesRegex(ValueError, "alternate terminal screen"):
            frames(header, [(0.1, "o", "Adapter not found")])


class SvgTests(unittest.TestCase):
    def test_links_the_caption_and_escapes_recorded_text_in_both_palettes(self):
        header = {"width": 8, "height": 2, "title": "Test & demo",
                  "caption": CAPTION, "session_script": SESSION_LINK}
        snapshots = frames(header, [(0.2, "o", "\x1b[32m<x&y>")])
        namespace = {"svg": "http://www.w3.org/2000/svg"}
        for theme in ("light", "dark"):
            with self.subTest(theme=theme):
                root = ElementTree.fromstring(svg(header, snapshots, theme, animate=True))
                caption = root.find("svg:a", namespace)
                self.assertEqual(caption.attrib["href"], SESSION_LINK)
                self.assertIn(CAPTION, "".join(caption.itertext()))
                self.assertIn("<x&y>", "".join(root.itertext()))
                self.assertIsNotNone(root.find(".//svg:set", namespace))


if __name__ == "__main__":
    unittest.main()


class TrimTest(unittest.TestCase):
    def test_drops_rows_no_frame_uses_and_keeps_one_spare(self):
        header = {"width": 4, "height": 6}
        screen = Screen(4, 6)
        screen.feed("ab\r\ncd")
        header2, snapshots = trim(header, [(0.0, screen.snapshot())])
        self.assertEqual(header2["height"], 3)
        self.assertEqual(len(snapshots[0][1]), 3)
