import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screens  # noqa: E402
from render import PALETTES  # noqa: E402

DATA = Path(__file__).resolve().parent / "testdata"
TINY = DATA / "tiny"


class Site:
    """A copy of the tiny site in a temporary directory that a test can change."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent / "testdata")
        self.root = Path(self.tmp.name) / "site"
        shutil.copytree(TINY, self.root)
        (self.root / "src" / "pages").mkdir(parents=True)
        (self.root / "src" / "docs").mkdir(parents=True)
        (self.root / "scripts").mkdir()
        return self

    def __exit__(self, *exc):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def manifest(self, change):
        path = self.root / "src" / "captures" / "screens" / "manifest.json"
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data))


class FragmentTests(unittest.TestCase):
    def test_matches_the_golden_fragment(self):
        golden = (DATA / "tiny.golden.html").read_text(encoding="utf-8")
        self.assertEqual(screens.screen_fragment("tiny", "auto", TINY, release="0.4.0"), golden)

    def test_is_byte_identical_when_built_twice(self):
        a = screens.screen_fragment("tiny", "dark", TINY, release="0.4.0")
        b = screens.screen_fragment("tiny", "dark", TINY, release="0.4.0")
        self.assertEqual(a, b)

    def test_carries_its_text_and_size(self):
        text = screens.screen_fragment("tiny", "auto", TINY, release="0.4.0")
        for part in ('data-screen="tiny"', 'width="152"', 'height="67"', "<title ", "<desc ", "&lt;&amp;&gt;"):
            self.assertIn(part, text)
        self.assertNotIn("<style", text)
        self.assertNotIn("fill=", text)

    def test_window_wraps_the_screen_with_a_title(self):
        figure = screens.screen_fragment("tiny", "dark", TINY, release="0.4.0")
        text = screens.window(figure, "oxidepm status", "ui-tui adapter", "dark")
        self.assertIn("hm-window-bar", text)
        self.assertIn("ui-tui adapter", text)
        self.assertIn(figure, text)

    def test_unknown_screen_stops_the_build(self):
        with self.assertRaises(SystemExit):
            screens.resolve("{{screen:nope}}", "0.4.0", TINY)

    def test_known_tokens_are_resolved(self):
        out = screens.resolve("a {{screen:tiny|pal=dark|class=x y}} b {{window:tiny}}", "0.4.0", TINY)
        self.assertIn('class="screen x y"', out)
        self.assertNotIn("{{", out)
        self.assertIn('id="tiny-2-t"', out)


class LabelTests(unittest.TestCase):
    def labels(self, release, version, since):
        with Site() as site:
            def change(data):
                data["binaries"]["version"] = version
                data["screens"][0]["since"] = since
            site.manifest(change)
            return screens.screen_fragment("tiny", "auto", site.root, release=release)

    def test_pre_release_binary_of_a_newer_screen(self):
        text = self.labels("0.4.0", "oxidepm 0.5.0-rc.9", "0.5.0")
        self.assertIn("from a 0.5.0-rc.9 development build", text)
        self.assertNotIn("a pre-release", text)
        self.assertIn("new in 0.5.0", text)

    def test_published_pre_release_binary_is_called_a_pre_release(self):
        screens.PUBLISHED_PRERELEASE = "0.5.0-rc.3"
        try:
            text = self.labels("0.4.0", "oxidepm 0.5.0-rc.3", "0.5.0")
        finally:
            screens.PUBLISHED_PRERELEASE = None
        self.assertIn("from oxidepm 0.5.0-rc.3, a pre-release", text)

    def test_final_binary_of_the_released_version(self):
        text = self.labels("0.5.0", "oxidepm 0.5.0", "0.5.0")
        self.assertNotIn("pre-release", text)
        self.assertNotIn("new in", text)

    def test_older_screen_from_a_pre_release_binary_has_no_badge(self):
        text = self.labels("0.4.0", "oxidepm 0.5.0-rc.9", "0.4.0")
        self.assertIn("development build", text)
        self.assertNotIn("new in", text)

    def test_version_helpers(self):
        self.assertEqual(screens.base("oxidepm 0.5.0-rc.4"), "0.5.0")
        self.assertTrue(screens.is_prerelease("0.5.0-rc.1", "0.5.0"))
        self.assertFalse(screens.is_prerelease("0.5.0", "0.5.0"))
        self.assertTrue(screens.is_new("0.5.0", "0.4.0"))
        self.assertFalse(screens.is_new("0.4.0", "0.4.0"))


class VerifyTests(unittest.TestCase):
    def messages(self, site):
        return screens.verify(site.root, None, quiet=True)

    def test_the_tiny_site_is_clean(self):
        with Site() as site:
            self.assertEqual(self.messages(site), [])

    def test_empty_core_commit_fails(self):
        with Site() as site:
            site.manifest(lambda d: d["binaries"].update(core_commit=""))
            self.assertTrue(any("core_commit" in m for m in self.messages(site)))

    def test_empty_sha256_and_version_fail(self):
        with Site() as site:
            site.manifest(lambda d: d["binaries"].update(sha256={}, version=""))
            found = " ".join(self.messages(site))
            self.assertIn("sha256", found)
            self.assertIn("version", found)

    def test_a_retired_panel_class_fails(self):
        with Site() as site:
            site.write("src/pages/index.html", '<figure class="hm-panel hm-panel-apps"></figure>')
            self.assertTrue(any("hm-panel" in m for m in self.messages(site)))

    def test_a_typed_docs_panel_fails_and_legacy_list_must_be_empty(self):
        with Site() as site:
            site.write("src/docs/a.md", '```term\n$ oxidepm x\nout\n```\n')
            self.assertTrue(any("a.md" in m for m in self.messages(site)))
            site.write("scripts/screens-legacy.txt", "src/docs/a.md\n")
            self.assertTrue(any("screens-legacy.txt" in m for m in self.messages(site)))

    def test_a_marked_up_prompt_counts_and_a_recorded_block_does_not(self):
        with Site() as site:
            site.write("src/captures/x.txt", "$ oxidepm y\n")
            site.manifest(lambda d: d.setdefault("captures", []).append({
                "id": "cap:x", "kind": "text-capture", "file": "../x.txt",
                "version": "oxidepm 0.5.0", "core_commit": "a" * 40,
                "shown": ["oxidepm y"], "captured_at": "2026-12-07T00:00:00Z",
                "script": "scripts/capture/session.sh",
            }))
            site.write("src/docs/a.md", '```term\n{hi:$} oxidepm x\n```\n```term cap="x"\n$ oxidepm y\n```\n')
            self.assertEqual(len([m for m in self.messages(site) if "a.md" in m]), 1)

    def test_protocol_json_is_not_a_terminal_panel(self):
        with Site() as site:
            site.write("src/captures/x.txt", "$ oxidepm y\n")
            site.manifest(lambda d: d.setdefault("captures", []).append({
                "id": "cap:x", "kind": "text-capture", "file": "../x.txt",
                "version": "oxidepm 0.5.0", "core_commit": "a" * 40,
                "shown": ["oxidepm y"], "captured_at": "2026-12-07T00:00:00Z",
                "script": "scripts/capture/session.sh",
            }))
            site.write("src/docs/a.md", '```term\n{hi:daemon:} {"jsonrpc":"2.0"}\n```\n')
            site.write("src/pages/a.html", '<pre class="term-body">{\n  "a": 1\n}</pre><pre class="term-body">{{cap:x}}</pre>')
            self.assertEqual(self.messages(site), [])

    def test_missing_text_capture_manifest_entry_or_file_fails(self):
        with Site() as site:
            site.write("src/captures/orphan.txt", "$ oxidepm status\n")
            site.write("src/pages/a.html", '<pre class="term-body">{{cap:orphan}}</pre>')
            site.write("src/docs/a.md", '```term cap="orphan"\n```\n')
            found = self.messages(site)
            self.assertTrue(any("a.html" in m and "cap:orphan" in m for m in found))
            self.assertTrue(any("a.md" in m and "cap:orphan" in m for m in found))
            site.manifest(lambda d: d.setdefault("captures", []).append({
                "id": "cap:orphan", "kind": "text-capture", "file": "../orphan.txt",
                "version": "oxidepm 0.5.0", "core_commit": "a" * 40,
                "shown": ["oxidepm status"], "captured_at": "2026-12-07T00:00:00Z",
                "script": "scripts/capture/session.sh",
            }))
            self.assertEqual(self.messages(site), [])
            (site.root / "src" / "captures" / "orphan.txt").unlink()
            self.assertTrue(any("orphan" in m for m in self.messages(site)))

    def test_every_cap_in_site_sources_has_a_manifest_entry(self):
        import build
        manifest = screens.load_manifest(screens.ROOT)
        cap_ids = {entry.get("id") for entry in manifest.get("captures", [])}
        used = set()
        for path in screens.page_sources(screens.ROOT):
            text = path.read_text(encoding="utf-8")
            for cap_path in build.captures_used(text):
                if cap_path.suffix == ".txt":
                    used.add(cap_path.stem)
        self.assertTrue(used)
        for name in sorted(used):
            self.assertIn(f"cap:{name}", cap_ids, f"missing manifest entry for cap:{name}")
            self.assertTrue((screens.ROOT / "src" / "captures" / f"{name}.txt").is_file())

    def test_build_capture_refuses_unlisted_capture(self):
        import build
        with Site() as site:
            site.write("src/captures/unlisted.txt", "$ oxidepm status\n")
            with patch.object(build, "ROOT", site.root), patch.object(build, "SRC", site.root / "src"):
                with self.assertRaises(SystemExit):
                    build.capture("unlisted")

    def test_literal_text_in_a_page_panel_fails(self):
        with Site() as site:
            site.write("src/pages/a.html", '<pre class="term-body wrap">$ oxidepm show</pre>')
            self.assertTrue(any("typed text" in m for m in self.messages(site)))

    def test_a_missing_screen_fails(self):
        with Site() as site:
            site.write("src/pages/a.html", "{{screen:nope}}")
            self.assertTrue(any("nope" in m for m in self.messages(site)))
            site.write("src/pages/a.html", "{{screen:tiny}}")
            (site.root / "src" / "captures" / "screens" / "tiny.cast").unlink()
            self.assertTrue(any("no recording" in m for m in self.messages(site)))

    def test_a_built_figure_without_a_title_fails(self):
        with Site() as site:
            out = site.root / "out"
            out.mkdir()
            good = screens.screen_fragment("tiny", "auto", site.root, release="0.4.0")
            (out / "good.html").write_text(good)
            self.assertEqual(screens.verify(site.root, out, quiet=True), [])
            (out / "bad.html").write_text(good.replace("<title ", "<ttl ").replace('width="152"', ""))
            found = " ".join(screens.verify(site.root, out, quiet=True))
            self.assertIn("no title", found)
            self.assertIn("no width", found)


class InstallCommandTests(unittest.TestCase):
    def found(self, text):
        import check
        with Site() as site:
            (site.root / "p.html").write_text(text)
            return check.install_commands(site.root)

    def test_named_versions_pass(self):
        import build
        self.assertEqual(self.found(f"<code>oxidepm update --version {build.RELEASE_VERSION}</code>"), [])
        with patch.object(build, "PRERELEASE_VERSION", "0.6.0-rc.1"):
            self.assertEqual(self.found("<code>oxidepm update --version 0.6.0-rc.1</code>"), [])

    def test_an_unpublished_version_fails(self):
        import build
        with patch.object(build, "PRERELEASE_VERSION", None):
            found = self.found("<code>oxidepm update --version 0.6.0-rc.1</code>")
        self.assertEqual(len(found), 1)
        self.assertIn(f"(allowed: {build.RELEASE_VERSION})", found[0])


class TrimTests(unittest.TestCase):
    def test_frame_ends_at_the_last_line_and_the_last_column(self):
        with Site() as site:
            text = screens.screen_fragment("tiny", "auto", site.root, release="0.4.0")
        self.assertIn('height="67"', text)
        self.assertIn('width="152"', text)


class ContrastTests(unittest.TestCase):
    def test_text_colours_reach_4_5_on_both_palettes(self):
        for name, (bg, fg, _sel, colors) in PALETTES.items():
            self.assertGreaterEqual(screens.contrast(fg, bg), 4.5, name)
            for index in list(range(1, 7)) + list(range(9, 15)):
                self.assertGreaterEqual(screens.contrast(colors[index], bg), 4.5, f"{name} {index}")

    def test_the_stylesheet_is_written_from_the_palettes(self):
        css = screens.palette_css()
        for name in PALETTES:
            self.assertIn(PALETTES[name][0], css)
        self.assertIn('[data-theme="dark"]', css)


if __name__ == "__main__":
    unittest.main()
