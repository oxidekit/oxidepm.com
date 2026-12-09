import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build

TRACE = build.SRC / "captures/rec/hero-trace.json"


class Replay(unittest.TestCase):
    def test_missing_or_invalid_trace_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.json"
            with self.assertRaisesRegex(SystemExit, "trace.json"):
                build.demos_page.replay_events(path)
            for text in ("{", "[]", '{"version":true}', '{"version":2}'):
                with self.subTest(text=text):
                    path.write_text(text)
                    with self.assertRaisesRegex(SystemExit, "trace.json"):
                        build.demos_page.replay_events(path)

    def test_invalid_event_kinds_and_timestamps_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.json"
            for key, value in (("event", "unknown"), ("observed_at", "2026-12-01"),
                               ("observed_at", "2000-01-01T00:00:00Z")):
                data = json.loads(TRACE.read_text())
                data["events"][1][key] = value
                path.write_text(json.dumps(data))
                with self.subTest(key=key, value=value), self.assertRaises(SystemExit):
                    build.demos_page.replay_events(path)

    def test_projection_retains_order_and_excludes_source_data(self):
        expected = ["start", "online", "crash", "backoff", "restart", "recovered", "agent_denied"]
        self.assertEqual([kind for kind, _ in build.demos_page.replay_events(TRACE)], expected)
        self.assertEqual([offset for _, offset in build.demos_page.replay_events(TRACE)],
                         [0, 4063, 12186, 12195, 15187, 16233, 32350])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.json"
            data = json.loads(TRACE.read_text())
            data["events"][0]["data"] = "fixture-only-metadata"
            data["caption"] = "<b>untrusted caption</b>"
            path.write_text(json.dumps(data))
            with patch.dict(build.demos_page.REPLAY_LABELS, {"start": '<b>& "Started"</b>'}):
                page = build.demos_page.replay_html(path)
            self.assertIn("&lt;b&gt;&amp; &quot;Started&quot;&lt;/b&gt;", page)
            self.assertNotIn("fixture-only-metadata", page)
            self.assertNotIn("untrusted caption", page)
            self.assertNotIn(data["events"][0]["observed_at"][:10], page)

    def test_build_includes_a_readable_sequence_next_to_the_recording(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            subprocess.run([sys.executable, build.ROOT / "scripts/build.py", "--out", out],
                           check=True, capture_output=True, text=True)
            page = (out / "demos/index.html").read_text()
            replay = page[page.index('id="event-replay"'):page.index('id="crash-restart"')]
            self.assertEqual(len(re.findall(r"<li data-event-step=", replay)), 7)
            self.assertIn('data-event-controls hidden', replay)
            self.assertIn('/assets/rec/hero.cast', replay)
            self.assertIn('/scripts/capture/session.sh', replay)
            self.assertFalse((out / "assets/rec/hero-trace.json").exists())
