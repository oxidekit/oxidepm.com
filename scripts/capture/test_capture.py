import hashlib
import json
import shutil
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
            path.write_text(json.dumps({"version": 2, "timestamp": 1796091269, "core_revision": GOOD}) + "\n")

        with TemporaryDirectory() as directory:
            path = Path(directory)
            for binary in BINARIES:
                (path / binary).touch(mode=0o755)
            (path / "BUILD-INFO.json").write_text(json.dumps({"commit": GOOD, "branch": "main"}))
            output = path / "recordings"
            shows = path / "screens"
            args = ["capture.py", "--bin-dir", directory, "--out", str(output), "--screens-out", str(shows),
                    "--session", "install-start", "--session", "status"]
            meta = {"version": "oxidepm 0.5.0-rc.4", "daemon_version": "oxidepmd 0.5.0-rc.4", "arch": "x86_64"}
            with patch("sys.argv", args), patch("capture.run"), patch("capture.record", record), \
                    patch("capture.image_id", return_value="sha256:abc"), patch("capture.render_cast"), \
                    patch("capture.read_meta", return_value=meta), patch("capture.image_python", return_value="3.14"):
                with self.assertRaisesRegex(RuntimeError, "Session failed"):
                    main()
            self.assertEqual(list(output.iterdir()), [output / "install-start.cast"])
            recorded = json.loads((shows / "manifest.json").read_text())["recordings"]
            self.assertEqual([r["id"] for r in recorded], ["install-start"])
            self.assertEqual(recorded[0]["kind"], "recording")
            self.assertEqual(recorded[0]["core_revision"], GOOD)
            self.assertEqual(recorded[0]["captured_at"], "2026-12-01T02:14:29Z")
            self.assertEqual(len(recorded[0]["cast_sha256"]), 64)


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
    def test_container_options_apply_to_recordings_and_the_python_probe(self):
        labels = ["project=demo", "purpose=capture"]
        name = "demo-capture-example"
        options = ["--name", name, "--label", labels[0], "--label", labels[1]]
        command = capture.docker_command(name, "base", Path("bin"), None, Path("out"),
                                         "status", 104, 36, (1000, 1000), labels)
        self.assertIn(" ".join(options), " ".join(command))
        result = CompletedProcess([], 0, stdout="Python 3.14\n")
        with patch("capture.subprocess.run", return_value=result) as docker:
            self.assertEqual(capture.image_python("base", name, labels), "3.14")
        self.assertIn(" ".join(options), " ".join(docker.call_args.args[0]))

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
    def merge(self, path, top, entries, recordings=()):
        return merge_manifest(path, top, {"tag": "t", "id": "sha256:1", "python": "3.14"}, entries, recordings)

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

    def test_recordings_are_kept_beside_the_screens_and_follow_the_same_rules(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            show = {"id": "hero", "session": "hero", "cast": "../rec/hero.cast", "kind": "recording"}
            self.merge(path, binaries(), [entry("crash-log")], [show])
            self.merge(path, binaries(), [entry("status-table")])
            document = json.loads(path.read_text())
            self.assertEqual([r["id"] for r in document["recordings"]], ["hero"])
            self.assertNotIn("binaries", document["recordings"][0])
            self.assertEqual(self.merge(path, binaries(commit=OTHER), [entry("hold-status")]),
                             ["crash-log", "status-table", "hero"])

    def test_a_dropped_screen_loses_its_orphan_cast(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            self.merge(path, binaries(), [entry("crash-log")])
            cast = Path(directory) / "crash-log.cast"
            cast.write_text("x")
            self.merge(path, binaries(commit=OTHER), [entry("hold-status")])
            self.assertFalse(cast.exists())

    def test_catalog_refuses_a_cast_from_another_commit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "manifest.json"
            self.merge(path, binaries(), [entry("status-table")])
            for name, commit in (("hero", GOOD), ("top", OTHER)):
                (root / f"{name}.cast").write_text(
                    json.dumps({"version": 2, "timestamp": 1, "core_revision": commit}) + "\n")
            self.assertEqual(capture.catalog_recordings(path, root, ["hero"]), [])
            self.assertEqual(json.loads(path.read_text())["recordings"][0]["id"], "hero")
            with self.assertRaisesRegex(SystemExit, "record it again"):
                capture.catalog_recordings(path, root, ["top"])

    def test_every_screen_has_a_session_and_a_size(self):
        for screen_id, screen in SCREENS.items():
            self.assertIn(f"screen-{screen_id}", capture.SESSIONS)
            self.assertEqual(capture.terminal_size(f"screen-{screen_id}"), (screen["cols"], screen["rows"]))

    def test_text_captures_merge_into_manifest_and_keep_screens_and_recordings(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            screens_dir = root / "screens"
            screens_dir.mkdir()
            path = screens_dir / "manifest.json"
            txt = root / "status-docs.txt"
            txt.write_text("$ oxidepm status\nID  NAME\n", encoding="utf-8")
            show = {"id": "hero", "session": "hero", "cast": "../rec/hero.cast", "kind": "recording"}
            self.merge(path, binaries(), [entry("status-table")], [show])
            cap_entry = capture.text_capture_entry(
                "status-docs", txt, ["oxidepm status"], binaries(), "2026-12-07T02:00:00Z"
            )
            self.assertEqual(cap_entry["id"], "cap:status-docs")
            self.assertEqual(cap_entry["kind"], "text-capture")
            self.assertEqual(cap_entry["version"], binaries()["version"])
            self.assertEqual(cap_entry["core_commit"], GOOD)
            self.assertEqual(cap_entry["shown"], ["oxidepm status"])
            self.assertEqual(cap_entry["script"], capture.SESSION_SCRIPT)
            dropped = capture.merge_manifest(
                path, binaries(), {"tag": "t", "id": "sha256:1", "python": "3.14"},
                [], [], [cap_entry],
            )
            self.assertEqual(dropped, [])
            document = json.loads(path.read_text())
            self.assertEqual([s["id"] for s in document["screens"]], ["status-table"])
            self.assertEqual([r["id"] for r in document["recordings"]], ["hero"])
            self.assertEqual([c["id"] for c in document["captures"]], ["cap:status-docs"])
            self.assertEqual(document["captures"][0]["sha256"], capture.sha256_file(txt))
            self.assertNotIn("binaries", document["captures"][0])
            # Re-recording with a different build drops stale text captures too.
            other_cap = capture.text_capture_entry(
                "status-more", txt, ["oxidepm status --more"], binaries(commit=OTHER), "2026-12-07T02:05:00Z"
            )
            dropped = capture.merge_manifest(
                path, binaries(commit=OTHER), {"tag": "t", "id": "sha256:1", "python": "3.14"},
                [], [], [other_cap],
            )
            self.assertIn("cap:status-docs", dropped)
            document = json.loads(path.read_text())
            self.assertEqual([c["id"] for c in document["captures"]], ["cap:status-more"])

    def test_captures_spec_lists_unique_valid_entries(self):
        specs = capture.load_captures_spec()
        self.assertGreaterEqual(len(specs), 20)
        names = [spec["name"] for spec in specs]
        self.assertEqual(len(names), len(set(names)))
        for spec in specs:
            self.assertIn(spec["actor"], ("human", "agent", "daemon"))
            self.assertTrue(spec["shown"])

    def test_docs_captures_session_copies_files_and_updates_manifest(self):
        fake_specs = [{"name": "status-docs", "actor": "human", "shown": ["oxidepm status"]}]

        def fake_record(command, cast_path, header, name):
            staging = cast_path.parent
            cap_dir = staging / "captures"
            cap_dir.mkdir(parents=True, exist_ok=True)
            (cap_dir / "status-docs.txt").write_text("$ oxidepm status\nID NAME\n\n", encoding="utf-8")
            cast_path.write_text(json.dumps({"version": 2, "timestamp": 1796091269, "core_revision": GOOD}) + "\n")

        with TemporaryDirectory() as directory:
            root = Path(directory)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            for binary in BINARIES:
                (bin_dir / binary).touch(mode=0o755)
            (bin_dir / "BUILD-INFO.json").write_text(json.dumps({"commit": GOOD, "branch": "main"}))
            adapters_dir = root / "adapters"
            adapters_dir.mkdir()
            rec_out = root / "captures" / "rec"
            screens_out = root / "captures" / "screens"
            captures_out = root / "captures"
            args = [
                "capture.py", "--bin-dir", str(bin_dir), "--adapters-dir", str(adapters_dir),
                "--out", str(rec_out), "--screens-out", str(screens_out),
                "--captures-out", str(captures_out), "--session", "docs-captures",
            ]
            meta = {"version": "oxidepm 0.5.0", "daemon_version": "oxidepmd 0.5.0", "arch": "x86_64"}
            with patch("sys.argv", args), patch("capture.record", fake_record), \
                    patch("capture.load_captures_spec", return_value=fake_specs), \
                    patch("capture.image_id", return_value="sha256:abc"), \
                    patch("capture.read_meta", return_value=meta), \
                    patch("capture.image_python", return_value="3.14"):
                main()
            self.assertEqual((captures_out / "status-docs.txt").read_text(), "$ oxidepm status\nID NAME\n")
            manifest = json.loads((screens_out / "manifest.json").read_text())
            self.assertEqual([c["id"] for c in manifest["captures"]], ["cap:status-docs"])
            self.assertEqual(manifest["captures"][0]["kind"], "text-capture")
            self.assertEqual(manifest["captures"][0]["version"], "oxidepm 0.5.0")
            self.assertEqual(manifest["captures"][0]["core_commit"], GOOD)
            self.assertEqual(manifest["captures"][0]["shown"], ["oxidepm status"])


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


class DerivedFrameTests(unittest.TestCase):
    def test_derives_logs_reproducibly_from_the_manifest_cast(self):
        captures = capture.ROOT / "src/captures"
        with TemporaryDirectory() as directory:
            out = Path(directory)
            manifest = out / "manifest.json"
            cast = out / "tui.cast"
            shutil.copyfile(captures / "screens/manifest.json", manifest)
            shutil.copyfile(captures / "rec/tui.cast", cast)
            capture.derive_gallery_frame(manifest, out)
            first = manifest.read_bytes()
            data = json.loads(first)
            frame = next(entry for entry in data["screens"] if entry["id"] == "tui-logs")
            self.assertEqual(frame["kind"], "derived")
            self.assertEqual(frame["cast"], "../rec/tui.cast")
            self.assertEqual(frame["cast_sha256"], capture.sha256_file(cast))
            capture.derive_gallery_frame(manifest, out)
            self.assertEqual(manifest.read_bytes(), first)
            cast.write_bytes(cast.read_bytes() + b"\n")
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                capture.derive_gallery_frame(manifest, out)
            self.assertEqual(manifest.read_bytes(), first)
