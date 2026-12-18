# Permission tiers

Safe, caution and dangerous requests, and what an AI actor may ask for.

Source: https://oxidepm.com/docs/ai-safety/permission-tiers/

Daemon requests have a tier. Human actors can use all tiers. Requests classified as `ai` get the limits below. [Agent connections](https://oxidepm.com/docs/ai-safety/agent-connections/) describes the same-UID boundary.

| Tier | Requests | An `ai` actor |
|---|---|---|
| safe | `status`, `status_snapshot`, `show`, `describe`, `logs`, `daemon_status`, `ping`, `hello`, `reap --list`, `audit.tail`, `audit.verify`, `approvals list`, `approvals show`, `adapter list`, `adapter info` | Yes, on every app, protected ones too. Approval reads return only the actor's own requests. |
| caution | `stop`, `restart`, `reload`, `scale`, `reap` | Only on an app marked `ai_control` and not `protected`. |
| caution | `approval.request`, `approval.cancel`, `approval.consume` | Yes, for its own approval requests (requesting, cancelling its own pending request, or consuming an approved one that has no separate handler adapter). |
| caution | `hold`, `release` | Never. An `ai` actor cannot set or clear holds, on any app. |
| caution | `save`, `resurrect` | Never. Both are global caution requests (recorded as `"tier": "caution"` in audit logs) and act on every app. |
| dangerous | `start` (and a config file: a spec is arbitrary code), `delete`, `flush` | Never. |
| dangerous | `kill`, `policy set`, `approvals approve`, `approvals deny`, `show --reveal`, `describe --reveal`, `adapter install`, `adapter enable`, `adapter disable`, `adapter remove`, `adapter rollback`, `adapter index.update` | Never. Human-only: refused for adapters too, whatever their grant. |

## Rules for caution requests

- An `ai` actor must name its apps: a name or an id, at most 10. `all` and `@tag` are refused for `stop`, `restart`, `reload`, `scale` and `reap`.
- The check is all or nothing. If one app of the request (an instance of a cluster counts) is not open to the actor, nothing runs, and the error names the apps that are not.
- The apps that passed the check are the ones acted on. An app that gains a tag or is created while the request is being checked is not touched.
- `restart` also starts an app that is at rest. That is how an AI brings back what it may control.
- `reap` ends survivors of completed jobs. An `ai` actor must name the app: `reap --all` is refused. `reap --list` only lists them, so it is a safe request.

*Terminal output of an agent's requests*

```text
agent$ oxidepm stop web --dry-run
ℹ Dry run of 'stop': this is what would happen. Nothing was changed.
  stop  web [step 0]  status running

agent$ oxidepm restart db
✗ ai:assistant may not restart protected app(s): db. A protected app is read-only for anything but a person
Error: ai:assistant may not restart protected app(s): db. A protected app is read-only for anything but a person

agent$ oxidepm delete api
✗ ai:assistant may not make the request 'delete': it is a dangerous request. Ask a person to run it
Error: ai:assistant may not make the request 'delete': it is a dangerous request. Ask a person to run it
```

The CLI prints the message. The code (`E_PROTECTED`, `E_POLICY_DENIED`) is in the [audit log](https://oxidepm.com/docs/ai-safety/audit-log/).

## Rate limits

An `ai` actor can restart or reload the same app once every 10 seconds and five times in ten minutes (`E_RATE_LIMITED`). More generally, a non-human actor is limited to 50 requests a second (a burst of 100), and requests that change something, or are refused for being dangerous, to 5 a minute (a burst of 10). An `ai` actor's allowance is shared by every `ai` actor on the same socket, so changing the label in the claim does not buy a new one.

## What the markers do not limit

The markers limit requests, not the daemon's own work. A crash restart, a `restart_cron` restart, a limit restart and the boot resurrect treat a protected app like any other.

## Adapters

Adapter requests use their own [grant](https://oxidepm.com/docs/adapters/permissions/). The grant sets `read`, `lifecycle` or `admin` and a scope for changes, plus `host.admission` for holds. `save` and `resurrect` are global caution requests, so they need `admin` and scope `all`. `kill`, `policy set`, `approvals approve`/`deny`, `show`/`describe --reveal` and adapter lifecycle writes require a human actor.
