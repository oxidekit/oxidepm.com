# Environment and hooks

What environment an app gets, how secrets are shown, and event hooks.

Source: https://oxidepm.com/docs/configuration/environment-and-hooks/

## The environment an app gets

An app does not get the daemon's environment. It gets:

1. `PATH`, `HOME`, `USER`, `LOGNAME`, `SHELL`, `LANG`, `LC_*`, `TZ` and `TMPDIR`,
2. then `--env` (`env` in a config file) and `--env-file` (`env_file`),
3. and `OPM_APP_ID` and `OPM_APP_NAME` from the daemon (`OPM_INSTANCE_ID` for a cluster instance).

`--env-inherit` gives the app the daemon's whole environment instead. That is the environment of the daemon, not of the shell that ran `oxidepm start`. Build steps (`cargo build`, `rustc`) always get the daemon's environment.

## Secrets are not shown

`status`, `show`, `describe` and `env list` do not show environment values. The daemon replaces every value with `<redacted>`, and keeps the keys visible. Hook and health-check scripts show as `<set>`. `oxidepm show <name> --reveal` is the one way to see them, and the daemon writes a line to its log each time it is asked. It is a dangerous request, so an AI actor cannot make it.

Command arguments, URLs, logs, other command output and config files are not scrubbed. Keep tokens out of them: use `env_file` or environment variables.

`oxidepm env set` and `env unset` are refused. The daemon has no request that changes the environment of a saved app. Pass `--env KEY=VALUE` when starting the app, or set `env` in the config file and start the file again.

*Terminal output of oxidepm env list*

```text
$ oxidepm env list api
api: no environment variables set
```

## Secret references

> **New in 0.6.0-rc.1.** `secret_env` needs OxidePM 0.6.0-rc.1 or later. [Upgrade](https://oxidepm.com/docs/getting-started/upgrade/) shows how to get the release candidate.

Instead of writing a password into `env`, map a variable name to the name of a secret:

*oxidepm.config.toml*

```toml
[[apps]]
name = "api"
binary = "./api"

[apps.secret_env]
DB_PASSWORD = "prod.db.password"
```

It is off by default. It needs a secrets provider adapter, which you build, import and enable yourself; the `secrets` [preview adapter](https://oxidepm.com/adapters/#preview-adapters) is one. When a person starts or restarts the app, the daemon asks that adapter for each value and puts it in the new process's environment only. If a value cannot be had, the app is not started. The `secrets` adapter also asks for an approval for each launch.

What follows from that:

- Only a person may start, import, restart, reload, scale or resurrect an app that uses `secret_env`.
- Restarts after a crash, a cron rule, a failed health check or a limit, and the resurrect at boot, do not fetch secrets. The app waits for a person to start it.
- Values are not written to the state database, the saved list, backups, the audit log or the daemon's log, and `status`, `show` (with `--reveal` too) and `describe` show the secret's name only. Build steps, hooks and health-check scripts do not get them.
- The app's standard output and error are scrubbed of the literal values before they reach the log files or a live log reader.

> **What it does not protect.** Any process that runs as the same Linux user can still read the app's environment under `/proc`, reach that user's secret stores or act as a person on the main socket. Run an agent you do not trust as another user, or give it only the agent socket. The app itself can print an encoded value, write it to a file or send it somewhere, and crash dumps, swap and hibernation can hold copies.

See [AI safety in the repository](https://github.com/oxidekit/oxidepm/blob/prod/docs/AI-SAFETY.md#secrets) for the full rules.

## Event hooks

```sh
oxidepm start ./app \
  --on-start   "./notify.sh started" \
  --on-stop    "./notify.sh stopped" \
  --on-crash   "./notify.sh crashed" \
  --on-restart "./notify.sh restarted"
```

In a config file the table is `hooks`, with the same four keys and a fifth, `on_error`, which runs when the app ends `errored` or turns `unhealthy`.

A hook runs as `sh -c` in its own process group and is killed with everything it started after 30 seconds. Its output is appended to `logs/<name>-hooks.log`. It gets `PATH`, `HOME` and a few other basics from the daemon, the app's own `env`, and these variables, where they apply: `OPM_APP_ID`, `OPM_APP_NAME`, `OPM_EVENT`, `OPM_PID`, `OPM_EXIT_CODE`, `OPM_REASON` and `OPM_RESTARTS`. The daemon's other variables are not passed on, not even with `--env-inherit`.
