import hashlib
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import capture
from capture import BINARIES, SCREENS, main, merge_manifest, provenance
from render import Screen, frames, svg, trim

GOOD = "0123456789abcdef0123456789abcdef01234567"
OTHER = "fedcba9876543210fedcba9876543210fedcba98"


def binaries(commit=GOOD, **extra):
    data = {"version": "oxidepm 0.5.0-rc.4", "daemon_version": "oxidepmd 0.5.0-rc.4",
            "core_commit": commit, "core_branch": "main", "arch": "x86_64",
            "sha256": {name: name * 2 for name in BINARIES},
            "tui_bundle_sha256": None, "tui_adapter_commit": None}
    data.update(extra)
    return data


def entry(screen_id="status-table", **extra):
    return dict({"id": screen_id, "session": f"screen-{screen_id}", "cast": f"{screen_id}.cast",
                 "rows": 5}, **extra)


class CaptureTests(unittest.TestCase):
    def test_keeps_a_completed_recording_if_a_later_session_fails(self):
        def record(command, path, header, name):
            if path.stem == "status":
                raise RuntimeError("Session failed")
            path.write_text("completed cast")

        with TemporaryDirectory() as directory:
            path = Path(directory)
            for binary in BINARIES:
                (path / binary).touch(mode=0o755)
            (path / "BUILD-INFO.json").write_text(json.dumps({"commit": GOOD, "branch": "main"}))
            output = path / "recordings"
            args = ["capture.py", "--bin-dir", directory, "--out", str(output),
                    "--session", "install-start", "--session", "status"]
            with patch("sys.argv", args), patch("capture.run"), patch("capture.record", record), \
                    patch("capture.image_id", return_value="sha256:abc"), patch("capture.render_cast"):
                with self.assertRaisesRegex(RuntimeError, "Session failed"):
                    main()
            self.assertEqual((output / "install-start.cast").read_text(), "completed cast")
            self.assertEqual(list(output.iterdir()), [output / "install-start.cast"])


class ProvenanceTests(unittest.TestCase):
    def check(self, revision, files=None, exists=True):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            if files is not None:
                (path / "BUILD-INFO.json").write_text(json.dumps(files))
            verified = CompletedProcess([], 0 if exists else 1, stdout=f"{revision}\n")
            with patch("capture.subprocess.run", return_value=verified):
                return provenance(path, path, None, revision)

    def test_refuses_missing_build_info_without_a_revision(self):
        with self.assertRaisesRegex(SystemExit, "--revision"):
            self.check(None)

    def test_refuses_a_short_revision(self):
        with self.assertRaisesRegex(SystemExit, "40-character"):
            self.check("0123abc")

    def test_refuses_a_revision_the_core_does_not_have(self):
        with self.assertRaisesRegex(SystemExit, "does not exist"):
            self.check(GOOD, exists=False)

    def test_accepts_a_full_revision_that_exists(self):
        self.assertEqual(self.check(GOOD)["commit"], GOOD)

    def test_reads_build_info_next_to_the_binaries(self):
        info = self.check(None, {"commit": GOOD, "branch": "cli-look", "tui_adapter_commit": OTHER})
        self.assertEqual(info, {"commit": GOOD, "branch": "cli-look", "tui_adapter_commit": OTHER})

    def test_refuses_a_build_info_without_a_full_commit(self):
        with self.assertRaisesRegex(SystemExit, "40-character"):
            self.check(None, {"commit": "abc"})


class ImageTests(unittest.TestCase):
    def test_tag_comes_from_the_dockerfile_hash(self):
        digest = hashlib.sha256((capture.HERE / "Dockerfile").read_bytes()).hexdigest()
        self.assertEqual(capture.image_tag(), f"oxidepm-capture-base:{digest[:8]}")

    def test_a_missing_image_exits_with_status_2_and_never_builds(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            for binary in BINARIES:
                (path / binary).touch(mode=0o755)
            (path / "BUILD-INFO.json").write_text(json.dumps({"commit": GOOD}))
            missing = CompletedProcess([], 1, stdout="")
            with patch("sys.argv", ["capture.py", "--bin-dir", directory, "--out", directory]), \
                    patch("capture.subprocess.run", return_value=missing) as docker, \
                    patch("capture.run") as build:
                with self.assertRaises(SystemExit) as raised:
                    main()
            self.assertEqual(raised.exception.code, 2)
            build.assert_not_called()
            self.assertEqual(docker.call_args.args[0][:3], ["docker", "image", "inspect"])

    def test_prepare_image_builds_the_tagged_image(self):
        with patch("sys.argv", ["capture.py", "--prepare-image"]), patch("capture.run") as build:
            main()
        self.assertEqual(build.call_args.args[:4], ("docker", "build", "-t", capture.image_tag()))


class ManifestTests(unittest.TestCase):
    def merge(self, path, top, entries):
        return merge_manifest(path, top, {"tag": "t", "id": "sha256:1", "python": "3.14"}, entries)

    def test_keeps_the_other_entries(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            self.merge(path, binaries(), [entry("status-table"), entry("crash-log")])
            self.merge(path, binaries(), [entry("status-table", rows=9)])
            screens = json.loads(path.read_text())["screens"]
            self.assertEqual([s["id"] for s in screens], ["crash-log", "status-table"])
            self.assertEqual(screens[1]["rows"], 9)
            self.assertEqual(screens[0]["rows"], 5)

    def test_refuses_an_empty_commit(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            with self.assertRaisesRegex(RuntimeError, "40-character"):
                self.merge(path, binaries(commit=""), [entry()])
            self.assertFalse(path.exists())

    def test_entries_from_other_binaries_keep_their_own_and_stale_ones_go(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            self.merge(path, binaries(), [entry("status-table"), entry("crash-log")])
            tui = binaries(tui_bundle_sha256="b" * 64, tui_adapter_commit=OTHER)
            self.assertEqual(self.merge(path, tui, [entry("tui-narrow")]), [])
            screens = {s["id"]: s for s in json.loads(path.read_text())["screens"]}
            self.assertEqual(screens["status-table"]["binaries"], binaries())
            self.assertNotIn("binaries", screens["tui-narrow"])
            self.assertEqual(self.merge(path, binaries(commit=OTHER), [entry("hold-status")]),
                             ["crash-log", "status-table", "tui-narrow"])
            self.assertEqual([s["id"] for s in json.loads(path.read_text())["screens"]], ["hold-status"])

    def test_every_screen_has_a_session_and_a_size(self):
        for screen_id, screen in SCREENS.items():
            self.assertIn(f"screen-{screen_id}", capture.SESSIONS)
            self.assertEqual(capture.terminal_size(f"screen-{screen_id}"), (screen["cols"], screen["rows"]))


class RowsTests(unittest.TestCase):
    def test_counts_the_used_rows_of_the_chosen_frame(self):
        header = {"version": 2, "width": 20, "height": 10, "screen": "alternate"}
        events = [[0.1, "o", "$ oxidepm monit\r\n"],
                  [0.2, "o", "\x1b[?1049hProcesses\r\nStop 'web'?"],
                  [0.3, "o", "\x1b[2J\x1b[HProcesses\r\nStop 'web'? y/n\r\nrow\r\nrow\r\nrow"],
                  [0.4, "o", "\x1b[?1049l"]]
        with TemporaryDirectory() as directory:
            cast = Path(directory) / "x.cast"
            cast.write_text("\n".join(json.dumps(x) for x in [header] + events) + "\n")
            screen = {"frame": {"contains": "Stop 'web'?"}}
            self.assertEqual(capture.screen_rows(screen, cast), 3)
            with self.assertRaises(RuntimeError):
                capture.screen_rows({"frame": {"contains": "nothing"}}, cast)


class GoldenTests(unittest.TestCase):
    def test_trim_of_a_small_cast_gives_the_expected_rows(self):
        header = {"version": 2, "width": 10, "height": 8, "title": "t", "caption": "c", "session_script": "s"}
        events = [(0.1, "o", "$ one\r\ntwo\r\n"), (0.2, "o", "three\r\n")]
        trimmed, snapshots = trim(header, frames(header, events))
        self.assertEqual(trimmed["height"], 4)
        last = ["".join(cell[0] for cell in row).rstrip() for row in snapshots[-1][1]]
        self.assertEqual(last, ["$ one", "two", "three", ""])

    def test_rendering_the_same_cast_twice_gives_the_same_bytes(self):
        header = {"version": 2, "width": 12, "height": 4, "title": "t", "caption": "c", "session_script": "s"}
        events = [(0.1, "o", "\x1b[1;32mok\x1b[0m done\r\n"), (0.5, "o", "next")]
        first = svg(*trim(header, frames(header, events)), "dark", True)
        second = svg(*trim(header, frames(header, events)), "dark", True)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
