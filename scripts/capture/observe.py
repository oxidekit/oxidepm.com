"""Wait for real fixture state and retain the observations used in the demo."""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from subprocess import check_output
from urllib.error import URLError
from urllib.request import urlopen

HOME = Path(os.environ["OXIDEPM_HOME"])
TRACE = Path("/demo/observations.jsonl")


def cli(*args):
    return json.loads(check_output(["oxidepm", *args, "--json"], timeout=5))


def app_status(name):
    return next((app for app in cli("status")["apps"] if app["name"] == name), {})


def wait_for(read, done, description):
    deadline = time.monotonic() + 12
    while True:
        value = read()
        if done(value):
            return value
        if time.monotonic() >= deadline:
            raise SystemExit(f"Timed out waiting for {description}. Last observation: {value}")
        time.sleep(0.05)


def observe(event, source, value):
    row = {"event": event, "observed_at": datetime.now(timezone.utc).isoformat(),
           "source": source, "data": value}
    with TRACE.open("a", encoding="utf-8") as trace:
        trace.write(json.dumps(row) + "\n")


def status(name, state, restarts, event):
    def matches(app):
        if app.get("state") != state:
            return False
        return restarts is None or app["restarts"] == restarts

    wanted = f"{name} {state}" if restarts is None else f"{name} {state} with {restarts} restarts"
    app = wait_for(lambda: app_status(name), matches, wanted)
    if event == "backoff" and app["last_exit"]["code"] != 1:
        raise SystemExit(f"Expected the worker to exit with code 1: {app}")
    if event:
        observe(event, "oxidepm status --json", app)


def http_get(url):
    try:
        with urlopen(url, timeout=1) as response:
            return response.read().decode("utf-8")
    except (URLError, TimeoutError):
        return ""


def web():
    return http_get("http://127.0.0.1:8080/")


def denial():
    output = check_output(["oxidepm", "audit", "--security", "--actor", "ai:demo-agent",
                           "--op", "stop", "--json"], text=True, timeout=5)
    entries = [json.loads(line) for line in output.splitlines()]
    row = next((row for row in entries if row.get("decision") == "deny"), None)
    if row is None:
        raise SystemExit(f"Expected a denied stop in the security audit: {entries}")
    observe("agent_denied", "oxidepm audit --security --json", row)


def survivors():
    wait_for(lambda: cli("reap", "--list", "batch"),
             lambda result: any(group["pids"] for group in result["jobs"]), "a recorded survivor")


def hold(expected=""):
    app = app_status("worker")
    actual = app["hold_reason"]
    if actual != (expected or None):
        raise SystemExit(f"Expected hold reason {expected!r}, got {actual!r}")
    print(json.dumps({key: app[key] for key in ("name", "state", "hold_reason")}))


def write_trace():
    events = [json.loads(line) for line in TRACE.read_text().splitlines()]
    messages = {
        "start": "Started worker with PID",
        "crash": "Process worker exited unexpectedly",
        "restart": "Restarting process worker",
    }
    for path in sorted(HOME.glob("daemon.log.*")):
        for line in path.read_text().splitlines():
            for event, message in tuple(messages.items()):
                if message in line:
                    events.append({"event": event, "observed_at": line.split()[0],
                                   "source": "oxidepmd log", "data": line})
                    del messages[event]
    if messages:
        raise SystemExit(f"Missing events in the daemon log: {', '.join(messages)}")
    events.sort(key=lambda entry: datetime.fromisoformat(entry["observed_at"]))
    Path("/recordings/hero-observations.json").write_text(json.dumps(events))


def main():
    action, *args = sys.argv[1:]
    if action == "status":
        name, state, restarts, *event = args
        count = None if restarts == "any" else int(restarts)
        status(name, state, count, next(iter(event), ""))
    elif action == "web":
        print(wait_for(web, bool, "the fixture HTTP server"), end="")
    elif action == "metrics":
        wait_for(lambda: http_get("http://127.0.0.1:9616/metrics"),
                 lambda body: "oxidepm_up 1" in body, "the Prometheus exporter")
    elif action == "denial":
        denial()
    elif action == "trace":
        write_trace()
    elif action == "survivors":
        survivors()
    elif action == "fingerprint":
        adapter = args[0] if args else "ui-tui"
        print(cli("adapter", "info", adapter)["fingerprint"])
    elif action == "hold":
        hold(*args)
    elif action == "worker-log":
        path = HOME / "logs" / "worker-out.log"
        wait_for(lambda: path.read_text() if path.exists() else "",
                 lambda output: "Worker restarted." in output, "the worker's restart log")
    elif action == "mailer-log":
        path = HOME / "logs" / "mailer-out.log"
        wait_for(lambda: path.read_text() if path.exists() else "",
                 lambda output: output.count("cannot reach smtp") >= 3, "the mailer's crash log")
    else:
        raise SystemExit(f"Unknown observation: {action}")


if __name__ == "__main__":
    main()
