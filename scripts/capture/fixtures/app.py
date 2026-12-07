import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from subprocess import DEVNULL, Popen


def web():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"OxidePM demo is ready\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(("127.0.0.1", 8080), Handler) as server:
        print("Listening on http://127.0.0.1:8080", flush=True)
        server.serve_forever()


def worker():
    restarted = Path("worker.failed")
    if not restarted.exists():
        print("Worker ready for the first job", flush=True)
        while not Path("worker.job").exists():
            time.sleep(0.05)
        restarted.touch()
        print("Job failed. Exiting with code 1.", flush=True)
        sys.exit(1)
    print("Worker restarted. Resuming the queue.", flush=True)
    while True:
        time.sleep(1)


def digest():
    while True:
        print("Digest job complete. Next run in 15 seconds.", flush=True)
        time.sleep(15)


def batch():
    # The detached helper remains alive long enough for the demo to list it.
    Popen(["/usr/bin/sleep", "30"], stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL,
          start_new_session=True)
    print("Batch job launched a background helper", flush=True)
    time.sleep(1)
    sys.exit(1)


def mailer():
    print("cannot reach smtp", flush=True)
    sys.exit(1)


if __name__ == "__main__":
    {"web": web, "worker": worker, "digest": digest, "batch": batch, "mailer": mailer}[sys.argv[1]]()
