import hashlib
import io
import os
import stat
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

import build

SCRIPT = build.ROOT / "install.sh"


def extract_function(source, name):
    lines = source.splitlines()
    out = []
    inside = False
    for line in lines:
        if not inside and line.startswith(f"{name}()"):
            inside = True
        if inside:
            out.append(line)
            if line == "}" or line == ")":
                break
    if not out:
        raise AssertionError(f"function {name} not found in {SCRIPT}")
    return "\n".join(out)


def make_release_archive(dest, fail_import=False):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        oxidepm_body = (
            "#!/bin/sh\n"
            '[ -n "$OXIDEPM_RECORD" ] && echo "$@" >> "$OXIDEPM_RECORD"\n'
            + (
                'if [ "$1" = adapter ]; then echo "sandbox enforcement unavailable" >&2; exit 1; fi\n'
                if fail_import
                else ""
            )
            + "echo oxidepm 0.6.0\n"
        ).encode("utf-8")
        for name, body in (
            ("oxidepm", oxidepm_body),
            ("oxidepmd", b"#!/bin/sh\necho oxidepmd 0.6.0\n"),
            ("oxidepm-sandbox", b"#!/bin/sh\necho oxidepm-sandbox 0.6.0\n"),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(body))

        # Bundled adapter tree with overly permissive file mode, nested dir, and symlink.
        for name, body, mode in (
            ("share/oxidepm/adapters/index.json", b"{}\n", 0o777),
            ("share/oxidepm/adapters/sub/data.txt", b"hello\n", 0o775),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            info.mode = mode
            tar.addfile(info, io.BytesIO(body))

        link = tarfile.TarInfo("share/oxidepm/adapters/sub/link.txt")
        link.type = tarfile.SYMTYPE
        link.linkname = "data.txt"
        tar.addfile(link)

    archive_bytes = buf.getvalue()
    dest.write_bytes(archive_bytes)
    return hashlib.sha256(archive_bytes).hexdigest()


def write_executable(path, content):
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)


class InstallScriptTests(unittest.TestCase):
    def test_shell_syntax_is_valid(self):
        result = subprocess.run(["sh", "-n", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_valid_release_tag_accepts_semver_and_rejects_malformed(self):
        source = SCRIPT.read_text(encoding="utf-8")
        fn = extract_function(source, "valid_release_tag")

        for tag in ("v0.6.0", "v0.6.0-rc.1", "v1.2.3-alpha.1.beta", "v10.20.30"):
            with self.subTest(valid=tag):
                res = subprocess.run(
                    ["sh", "-c", f"{fn}\nvalid_release_tag \"$1\"", "--", tag],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, f"expected valid tag {tag!r}")

        for tag in (
            "",
            "0.6.0",
            "v0.6",
            "v0.6.0-",
            "v0.6.0-.",
            "v0.6.0-..",
            "v0.6.0-rc.",
            "v0.6.0-rc..1",
            "v0.6.0-.rc.1",
            "v0.6.0-rc-1",
            "v0.6.0/../../evil",
            "v0.6.0\nv0.6.0",
        ):
            with self.subTest(invalid=tag):
                res = subprocess.run(
                    ["sh", "-c", f"{fn}\nvalid_release_tag \"$1\"", "--", tag],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(res.returncode, 0, f"expected invalid tag {tag!r}")

    def test_select_version_uses_valid_release_tag(self):
        source = SCRIPT.read_text(encoding="utf-8")
        snippet = "\n".join(
            [
                "set -e",
                extract_function(source, "error"),
                extract_function(source, "valid_release_tag"),
                extract_function(source, "select_version"),
                'select_version; printf "%s\\n" "$VERSION"',
            ]
        )

        for given, expected in (("0.6.0", "v0.6.0"), ("v0.6.0-rc.1", "v0.6.0-rc.1")):
            with self.subTest(valid=given):
                env = dict(os.environ, OXIDEPM_VERSION=given)
                res = subprocess.run(["sh", "-c", snippet], env=env, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual(res.stdout.strip(), expected)

        for bad in ("1", "0.6", "0.6.0-..", "0.6.0-rc.", "v0.6.0-rc..1", "0.6.0/evil"):
            with self.subTest(invalid=bad):
                env = dict(os.environ, OXIDEPM_VERSION=bad)
                res = subprocess.run(["sh", "-c", snippet], env=env, capture_output=True, text=True)
                self.assertNotEqual(res.returncode, 0, f"expected rejection of {bad!r}")
                self.assertIn("Invalid release tag:", res.stdout + res.stderr)

    def _run_installer(self, tmp, install_dir, fail_import=False, extra_bins=None):
        served = tmp / "served"
        served.mkdir()
        archive = served / "archive.tar.gz"
        digest = make_release_archive(archive, fail_import=fail_import)
        arch = os.uname().machine
        target = f"{arch}-unknown-linux-gnu"
        (served / "checksums.txt").write_text(
            f"{digest}  oxidepm-{target}.tar.gz\n", encoding="utf-8"
        )

        fake_bin = tmp / "bin"
        fake_bin.mkdir()
        # Fake curl serves checksums.txt or archive.tar.gz from local fixtures; no network.
        write_executable(
            fake_bin / "curl",
            f"""#!/bin/sh
out=""
url=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o) out="$2"; shift 2 ;;
        -w) shift 2 ;;
        -*) shift ;;
        *) url="$1"; shift ;;
    esac
done
case "$url" in
    */checksums.txt) cp "{served / 'checksums.txt'}" "$out" ;;
    *.tar.gz) cp "{archive}" "$out" ;;
    *) exit 22 ;;
esac
""",
        )
        # Symlink only required utilities so minisign is absent and tests stay offline.
        for tool in ("sh", "uname", "id", "mktemp", "tar", "gzip", "rm", "mkdir", "cp", "dirname",
                     "awk", "grep", "cut", "sha256sum", "install"):
            for d in ("/usr/bin", "/bin"):
                cand = Path(d) / tool
                if cand.exists() and not (fake_bin / tool).exists():
                    (fake_bin / tool).symlink_to(cand)
                    break

        if extra_bins:
            for name, content in extra_bins.items():
                p = fake_bin / name
                if p.exists() or p.is_symlink():
                    p.unlink()
                write_executable(p, content)

        record = tmp / "oxidepm-calls.log"
        env = {
            "PATH": str(fake_bin),
            "HOME": str(tmp),
            "TMPDIR": str(tmp),
            "OXIDEPM_VERSION": "0.6.0",
            "INSTALL_DIR": str(install_dir),
            "OXIDEPM_RECORD": str(record),
        }
        res = subprocess.run(["/bin/sh", str(SCRIPT)], env=env, capture_output=True, text=True)
        return res, record

    def test_missing_user_writable_install_dir_and_hardened_bundle_tree(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            install_dir = tmp / "prefix" / "nested" / "bin"
            sudo_log = tmp / "sudo.log"
            extra = {
                "sudo": f'#!/bin/sh\necho "$@" >> "{sudo_log}"\nexit 99\n',
            }
            res, record = self._run_installer(tmp, install_dir, extra_bins=extra)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertFalse(sudo_log.exists(), "sudo must not be called for user-writable INSTALL_DIR")

            for binary in ("oxidepm", "oxidepmd", "oxidepm-sandbox"):
                p = install_dir / binary
                self.assertTrue(p.is_file(), f"missing {binary}")
                self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o755)

            bundle_dir = install_dir.parent / "share" / "oxidepm" / "adapters"
            self.assertEqual(stat.S_IMODE(bundle_dir.stat().st_mode), 0o755)
            index_file = bundle_dir / "index.json"
            self.assertEqual(stat.S_IMODE(index_file.stat().st_mode), 0o644)
            sub_dir = bundle_dir / "sub"
            self.assertEqual(stat.S_IMODE(sub_dir.stat().st_mode), 0o755)
            data_file = sub_dir / "data.txt"
            self.assertEqual(stat.S_IMODE(data_file.stat().st_mode), 0o644)
            link_file = sub_dir / "link.txt"
            self.assertTrue(link_file.is_symlink(), "symlink in bundle must be preserved")
            self.assertEqual(os.readlink(link_file), "data.txt")

            self.assertIn(
                "adapter import --bundled --tag runtime --enable --yes",
                record.read_text(encoding="utf-8"),
            )

    def test_missing_unwritable_install_dir_falls_back_to_sudo_install_d(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            locked = tmp / "locked"
            locked.mkdir()
            locked.chmod(0o555)
            try:
                install_dir = locked / "bin"
                sudo_log = tmp / "sudo.log"
                # Fake sudo records args and stops cleanly on the first directory-creation call.
                extra = {
                    "sudo": f'#!/bin/sh\necho "$@" >> "{sudo_log}"\nexit 42\n',
                }
                res, _ = self._run_installer(tmp, install_dir, extra_bins=extra)
                self.assertEqual(res.returncode, 42, res.stdout + res.stderr)
                self.assertTrue(sudo_log.exists(), "expected sudo fallback")
                first_call = sudo_log.read_text(encoding="utf-8").splitlines()[0]
                self.assertEqual(
                    first_call,
                    f"install -d -m 0755 -o root -g root -- {install_dir}",
                )
            finally:
                locked.chmod(0o755)

    def test_root_creates_missing_install_dir_with_install_d(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            install_dir = tmp / "rootprefix" / "bin"
            install_log = tmp / "install.log"
            real_install = "/usr/bin/install" if Path("/usr/bin/install").exists() else "/bin/install"
            # Mock id=0 and intercept external `install` to record args and drop `-o root -g root`
            # so non-root test execution succeeds.
            extra = {
                "id": "#!/bin/sh\necho 0\n",
                "install": f"""#!/bin/sh
echo "$@" >> "{install_log}"
args=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o|-g) shift 2 ;;
        *) args="$args '$(printf '%s' "$1" | sed "s/'/'\\\\''/g")'"; shift ;;
    esac
done
eval exec "{real_install}" $args
""",
                "sed": "#!/bin/sh\nexec /usr/bin/sed \"$@\"\n"
                if Path("/usr/bin/sed").exists()
                else "#!/bin/sh\nexec /bin/sed \"$@\"\n",
            }
            res, _ = self._run_installer(tmp, install_dir, extra_bins=extra)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            calls = install_log.read_text(encoding="utf-8").splitlines()
            self.assertIn(
                f"-d -m 0755 -o root -g root -- {install_dir}",
                calls,
            )

    def test_failed_runtime_import_prints_enable_allow_unenforced_hint(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            install_dir = tmp / "prefix" / "bin"
            res, _ = self._run_installer(tmp, install_dir, fail_import=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            output = res.stdout + res.stderr
            self.assertIn("oxidepm adapter enable <name> --allow-unenforced", output)
            self.assertNotIn("add --allow-unenforced", output)


if __name__ == "__main__":
    unittest.main()
