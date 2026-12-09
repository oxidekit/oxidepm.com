import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class BenchmarkModuleTests(unittest.TestCase):
    def test_fixture_data_renders_expected_tables_and_svgs(self):
        import benchmarks

        data = benchmarks.load_dataset(ROOT)
        idle_html = benchmarks.render_block("idle-table", data)
        self.assertIn('data-bench="idle-table"', idle_html)
        self.assertIn("16.69", idle_html)
        self.assertIn("19.32", idle_html)
        self.assertIn("1.783%", idle_html)
        self.assertIn("23.94", idle_html)
        self.assertIn("74.2", idle_html)

        lifecycle_html = benchmarks.render_block("lifecycle-table", data)
        self.assertIn("11.0", lifecycle_html)
        self.assertIn("42.3", lifecycle_html)
        self.assertIn("261.8", lifecycle_html)
        self.assertIn("41.2", lifecycle_html)
        self.assertIn("510.9", lifecycle_html)

        crash_html = benchmarks.render_block("crash-table", data)
        self.assertIn("109.94 s", crash_html)
        self.assertIn("200 / 0", crash_html)
        self.assertIn("510.57 ms", crash_html)
        self.assertIn("511.04 ms", crash_html)
        self.assertIn("20 / 0", crash_html)

        soak_html = benchmarks.render_block("soak-table", data)
        self.assertIn("8,640", soak_html)
        self.assertIn("0.00 KiB/hour", soak_html)
        self.assertIn("19,572", soak_html)
        self.assertIn("20,520", soak_html)
        self.assertIn("1,439 / 0", soak_html)
        self.assertIn("287 / 0", soak_html)

        for chart in ("idle-chart", "lifecycle-chart", "soak-chart"):
            with self.subTest(chart=chart):
                svg_html = benchmarks.render_block(chart, data)
                self.assertIn("<svg ", svg_html)
                self.assertIn('role="img"', svg_html)
                self.assertIn("<title ", svg_html)
                self.assertIn("<desc ", svg_html)
                self.assertNotIn("#", svg_html)
                self.assertNotIn("<script", svg_html.lower())

    def test_digit_check_fails_on_typed_numbers_outside_generated_blocks(self):
        import benchmarks

        cases = (
            "<p>Idle daemon takes 19.3 MB.</p>",
            "<p>Idle daemon takes 19.32 MiB.</p>",
            "<p>Starts in 11.0 ms.</p>",
            "<p>Soak ran for 86400 s.</p>",
            "<p>CPU usage was 1.78%.</p>",
            "<p>Runs 2x faster.</p>",
        )
        for snippet in cases:
            with self.subTest(snippet=snippet):
                page = (
                    '<!doctype html><html lang="en"><head><title>Benchmarks</title></head>'
                    '<body><main id="main"><h1>Benchmarks</h1>'
                    '<div data-bench="idle-table">19.32 MiB</div>'
                    f"{snippet}</main></body></html>"
                )
                problems = benchmarks.verify_page_html("benchmarks/index.html", page, comparators_measured=[])
                self.assertTrue(any("outside generated block" in p for p in problems), problems)

    def test_digit_check_allows_versions_and_generated_blocks(self):
        import benchmarks

        page = (
            '<!doctype html><html lang="en"><head><title>Benchmarks</title></head>'
            '<body><main id="main"><h1>Measured performance</h1>'
            "<p>Measured on OxidePM 0.5.0 for Linux x86_64 with kernel 7.0.0-44-generic.</p>"
            '<div data-bench="idle-table"><p>19.32 MiB, 1.783%, 11.0 ms, 86400 s</p></div>'
            "</main></body></html>"
        )
        problems = benchmarks.verify_page_html("benchmarks/index.html", page, comparators_measured=[])
        self.assertEqual(problems, [])

    def test_claims_check_fails_on_banned_words(self):
        import benchmarks

        banned = (
            "fastest",
            "zero",
            "secure",
            "unhackable",
            "production-ready",
            "guarantee",
            "faster than",
            "lighter than",
        )
        for word in banned:
            with self.subTest(word=word):
                page = (
                    '<!doctype html><html lang="en"><head><title>Benchmarks</title></head>'
                    '<body><main id="main"><h1>Measured performance</h1>'
                    f'<div data-bench="idle-table">19.32 MiB</div><p>This run is {word} for workloads.</p>'
                    "</main></body></html>"
                )
                problems = benchmarks.verify_page_html("benchmarks/index.html", page, comparators_measured=[])
                self.assertTrue(any("claims:" in p for p in problems), problems)

    def test_check_script_rejects_typed_number_on_built_benchmarks_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            subprocess.run([sys.executable, ROOT / "scripts/build.py", "--out", out],
                           check=True, capture_output=True, text=True)
            bench_page = out / "benchmarks" / "index.html"
            self.assertTrue(bench_page.is_file(), "benchmarks/index.html not built")
            tampered = bench_page.read_text(encoding="utf-8").replace(
                "</main>", "<p>Typed claim: 12.5 ms latency.</p></main>"
            )
            bench_page.write_text(tampered, encoding="utf-8")
            res = subprocess.run([sys.executable, ROOT / "scripts/check.py", out],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertIn("outside generated block", res.stderr)

    def test_check_script_rejects_banned_claim_on_built_benchmarks_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            subprocess.run([sys.executable, ROOT / "scripts/build.py", "--out", out],
                           check=True, capture_output=True, text=True)
            bench_page = out / "benchmarks" / "index.html"
            tampered = bench_page.read_text(encoding="utf-8").replace(
                "</main>", "<p>The fastest process manager with zero overhead.</p></main>"
            )
            bench_page.write_text(tampered, encoding="utf-8")
            res = subprocess.run([sys.executable, ROOT / "scripts/check.py", out],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertIn("claims:", res.stderr)

    def test_manifest_checksum_mismatch_fails_verify(self):
        import benchmarks

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "repo"
            tmp_out = Path(tmp) / "out"
            shutil.copytree(ROOT / "src" / "benchmarks", tmp_root / "src" / "benchmarks")
            shutil.copytree(ROOT / "src" / "benchmarks", tmp_out / "assets" / "benchmarks")
            (tmp_out / "benchmarks").mkdir(parents=True)
            (tmp_out / "benchmarks" / "index.html").write_text(
                '<!doctype html><html lang="en"><head><title>Benchmarks</title></head>'
                '<body><main id="main"><h1>Measured performance</h1>'
                '<div data-bench="idle-table">19.32 MiB</div></main></body></html>',
                encoding="utf-8",
            )
            (tmp_root / "src" / "benchmarks" / "soak" / "trend.json").write_text(
                '{"alarms": [], "samples": 8640, "schema": 1, "trend_samples": 7560}\n',
                encoding="utf-8",
            )
            problems = benchmarks.verify(tmp_root, tmp_out)
            self.assertTrue(any("sha256" in p for p in problems), problems)

    def test_benchmark_text_names_the_measured_release_not_the_current_one(self):
        import contextlib
        import io
        import json
        from unittest.mock import patch

        import build

        measured = json.loads((ROOT / "src/benchmarks/manifest.json").read_text())["oxidepm_version"]
        self.assertEqual(build.BENCHMARK_VERSION, measured)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            with patch.object(build, "RELEASE_VERSION", "9.9.9"), patch.object(build, "OUT", build.OUT), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                build.main(["--out", str(out)])
            page = (out / "benchmarks/index.html").read_text(encoding="utf-8")
            self.assertIn(f"soak results for OxidePM {measured} on", page)
            self.assertNotIn("9.9.9", page)
            for name in ("llms.txt", "llms-full.txt"):
                lines = [line for line in (out / name).read_text(encoding="utf-8").splitlines()
                         if line.startswith("- [Benchmarks](")]
                with self.subTest(name=name):
                    for line in lines:
                        self.assertIn(f"measured OxidePM {measured} performance", line)
            self.assertIn(f"measured OxidePM {measured} performance",
                          (out / "llms.txt").read_text(encoding="utf-8"))

    def test_two_builds_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_a = Path(tmp) / "a"
            out_b = Path(tmp) / "b"
            for out in (out_a, out_b):
                subprocess.run([sys.executable, ROOT / "scripts/build.py", "--out", out],
                               check=True, capture_output=True, text=True)

            def tree_hashes(base):
                return {
                    str(p.relative_to(base)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(base.rglob("*"))
                    if p.is_file()
                }

            self.assertEqual(tree_hashes(out_a), tree_hashes(out_b))


if __name__ == "__main__":
    unittest.main()
