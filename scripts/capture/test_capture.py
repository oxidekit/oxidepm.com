from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from capture import BINARIES, main


class CaptureTests(unittest.TestCase):
    def test_keeps_a_completed_recording_if_a_later_session_fails(self):
        def record(command, path, header, name):
            if path.stem == "status":
                raise RuntimeError("Session failed")
            path.write_text("completed cast")

        with TemporaryDirectory() as directory:
            path = Path(directory)
            for binary in BINARIES:
                executable = path / binary
                executable.touch(mode=0o755)
            output = path / "recordings"
            args = ["capture.py", "--bin-dir", directory, "--out", str(output),
                    "--session", "install-start", "--session", "status"]
            with patch("sys.argv", args), patch("capture.run"), patch("capture.record", record), \
                    patch("capture.render_cast"):
                with self.assertRaisesRegex(RuntimeError, "Session failed"):
                    main()
            self.assertEqual((output / "install-start.cast").read_text(), "completed cast")
            self.assertEqual(list(output.iterdir()), [output / "install-start.cast"])


if __name__ == "__main__":
    unittest.main()
