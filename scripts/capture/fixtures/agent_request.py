"""File an approval request on the agent socket and print its id."""
import json
import os
import socket

request = {
    "protocol": 2,
    "request_id": "worker-runbook",
    "actor": os.environ["OXIDEPM_ACTOR"],
    "request": {
        "type": "approval.request",
        "kind": "docs.publish",
        "subject": "worker runbook",
        "purpose": "Publish the updated worker runbook",
    },
}
with socket.socket(socket.AF_UNIX) as conn:
    conn.settimeout(5)
    conn.connect(os.environ["OXIDEPM_SOCKET"])
    conn.sendall((json.dumps(request) + "\n").encode())
    with conn.makefile("rb") as stream:
        response = json.loads(stream.readline())["response"]
if response["type"] != "approval":
    raise SystemExit(response)
print(response["approval"]["id"])
