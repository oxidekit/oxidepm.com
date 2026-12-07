"""Run an interactive CLI command in a PTY and print the rendered screen at a prompt."""
import codecs
import errno
import fcntl
import os
import pty
import select
import struct
import subprocess
import sys
import termios
import time

sys.path.insert(0, "/capture")
from render import Screen  # noqa: E402


def main():
    needle = sys.argv[1]
    reply = sys.argv[2].encode()
    command = sys.argv[3:]
    width, height = 240, 60
    master, slave = pty.openpty()
    screen = Screen(width, height)
    decoder = codecs.getincrementaldecoder("utf-8")()
    captured = None
    env = dict(os.environ, NO_COLOR="1", TERM="xterm-256color")
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
        with subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave,
                              env=env, start_new_session=True) as proc:
            os.close(slave)
            slave = None
            deadline = time.monotonic() + 15
            while True:
                if time.monotonic() > deadline:
                    raise SystemExit(f"Timed out waiting for {needle!r}. Screen:\n{screen.text()}")
                if select.select([master], [], [], 0.05)[0]:
                    try:
                        data = os.read(master, 65536)
                    except OSError as error:
                        if error.errno != errno.EIO:
                            raise
                        data = b""
                    if not data:
                        decoder.decode(b"", final=True)
                        break
                    text = decoder.decode(data)
                    if text:
                        screen.feed(text)
                        if captured is None and needle in screen.text():
                            captured = "\n".join(line.rstrip() for line in screen.text().splitlines()).rstrip()
                            os.write(master, reply)
            proc.wait(timeout=5)
    finally:
        if slave is not None:
            os.close(slave)
        os.close(master)
    if captured is None:
        raise SystemExit(f"Prompt {needle!r} never appeared. Screen:\n{screen.text()}")
    print(captured)


if __name__ == "__main__":
    main()
