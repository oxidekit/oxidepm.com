# JSON output

The --json flag, and what it prints.

Source: https://oxidepm.com/docs/commands/json-output/

Most commands take `--json` and print JSON instead of a table.

*Terminal output of oxidepm --json status*

```text
$ oxidepm --json status
{
  "schema": 1,
  "apps": [
    {
      "id": 1,
      "name": "db",
      "state": "running",
      "desired": "running",
      "pid": 125,
      "tree": {
        "process_count": 1,
        "cpu_percent": 0.0,
        "memory_bytes": 7917568
      },
      "open_fds": 3,
      "seconds_since_output": 2,
      "restarts": 0,
      "hold_reason": null,
      "hold_until": null,
      "wait_reason": null,
      "health": {
        "healthy": true,
        "last_check_at": null,
        "failures": 0
      },
      "last_exit": null
    },
    {
      "id": 2,
      "name": "api",
      "state": "running",
      "desired": "running",
      "pid": 126,
      "tree": {
        "process_count": 1,
        "cpu_percent": 0.0,
        "memory_bytes": 21618688
      },
      "open_fds": 4,
      "seconds_since_output": 0,
      "restarts": 0,
      "hold_reason": null,
      "hold_until": null,
      "wait_reason": null,
      "health": {
        "healthy": true,
        "last_check_at": "2026-12-09T23:18:37.147Z",
        "failures": 0
      },
      "last_exit": null
    },
    {
      "id": 3,
      "name": "web",
      "state": "running",
      "desired": "running",
      "pid": 252,
      "tree": {
        "process_count": 0,
        "cpu_percent": 0.0,
        "memory_bytes": 0
      },
      "open_fds": null,
      "seconds_since_output": 0,
      "restarts": 0,
      "hold_reason": null,
      "hold_until": null,
      "wait_reason": null,
      "health": {
        "healthy": true,
        "last_check_at": null,
        "failures": 0
      },
      "last_exit": null
    }
  ]
}
```

The response carries a `schema` version and an `apps` list. A running app has `"state": "running"`: the table calls it `online`.

## Open files

> **New in 0.6.0-rc.1.** Each row of `oxidepm status --json` also has `open_fds`. The recording above is from 0.5.0, which does not have it.

`open_fds` is the latest sampled number of open file descriptors of the app's whole process tree, added up. It is `null` when no process is running or the count is not available.

## Other output

- `oxidepm --json show <name>` prints the same fields plus the command, working directory, arguments, `last_exit_code`, `healthy` and the two policy markers.
- `oxidepm --json <command> --dry-run` prints the plan: `op`, a `decision`, an `items` list with one entry per app (`id`, `name`, `action`, `detail`, `order`) and `warnings`.
- `oxidepm --json audit` prints one audit record per line.

An error is printed as text, with a non-zero exit code, in `--json` mode too. The stable `E_` code of an error is on the daemon's socket, in the audit log and in the adapter protocol; see [Error codes](https://oxidepm.com/docs/commands/error-codes/).
