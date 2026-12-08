# Messages

Every method the daemon and an adapter may send.

Source: https://oxidepm.com/docs/adapter-protocol/messages/

## Daemon to adapter: requests

The adapter answers each with a `result` or an `error`.

| Method | Params | Result |
|---|---|---|
| `initialize` | `protocols`, `host`, `adapter`, `kind`, `grant`, `paths`, `limits` | `{protocol, name, version}` |
| `ping` | `{}` | `{}`. Sent every 15 seconds to a service. |
| `shutdown` | `{}` | `{}`. Sent when the adapter is stopped. |
| `runtime.prepare` | `spec`, `path_hint`, `phase` (`start` or `restart`) | `{steps, notes}` |
| `runtime.plan` | `spec`, `steps_done` | `{program, args, cwd, extra_env, binary_path}` |
| `command.invoke` | `verb`, `argv`, `cwd`, `dry_run`, `actor`, `tty` | `{exit_code, result?}` |

`runtime.prepare` and `runtime.plan` are how a runtime adapter launches an app while the core still owns the child. The adapter returns data: build steps (an `id`, an `argv`, a `cwd`, extra environment, a timeout, whether to capture output, and whether the step is optional), and then a launch plan (a program, arguments, a working directory and extra environment). The core checks and runs the steps in their own process group and spawns the plan itself. The adapter runs nothing. The `spec` it sees is a redacted view: the keys of the environment with the value `<redacted>`.

*runtime.prepare and its reply*

```text
daemon:  {"jsonrpc":"2.0","id":4,"method":"runtime.prepare","params":{"spec":{"name":"web","runtime":"node","command":"server.js","args":["--port","3000"],"cwd":"/srv/web","tags":["prod"],"ports":[3000],"instances":1,"env":{"DATABASE_URL":"<redacted>"},"options":{"node_args":["--max-old-space-size=512"]}},"path_hint":"/usr/local/bin:/usr/bin","phase":"start"}}
adapter: {"jsonrpc":"2.0","id":4,"result":{"steps":[{"id":"install","argv":["npm","ci"],"cwd":"/srv/web","env_add":{"CI":"1"},"timeout_secs":600,"capture":"none","capture_max":65536,"optional":true,"description":"Install dependencies"}],"notes":["lockfile found"]}}
```

`command.invoke` runs a command that an adapter added to the CLI. The `actor` is the class and label of whoever asked. The `init` adapter supports dry runs and returns the generated configuration. For a verb in `session` mode, the request travels over the connection of the session instead. See [Session verbs](https://oxidepm.com/docs/adapter-protocol/lifecycle/#session-verbs).

*command.invoke and its reply*

```text
daemon:  {"jsonrpc":"2.0","id":6,"method":"command.invoke","params":{"verb":"init","argv":[],"cwd":"/srv/web","dry_run":true,"actor":{"class":"human","label":"cli"},"tty":false}}
adapter: {"jsonrpc":"2.0","id":6,"result":{"exit_code":0,"result":{"path":"/srv/web/oxidepm.config.toml","config":"[[apps]]\nname = \"web\"\nmode = \"npm\"\nscript = \"start\"\ncwd = \".\"\n","written":false}}}
```

## Daemon to adapter: notifications

No answer.

| Method | Params |
|---|---|
| `initialized` | `{}` |
| `event` | `{seq, kind, family, at, app?, data, options?, dropped_before?}`. See [Events](https://oxidepm.com/docs/adapter-protocol/events/). |
| `cancel` | `{id}`: the request with that id was abandoned, and a late answer will be dropped. |

## Adapter to daemon

| Method | Kind | What it does |
|---|---|---|
| `host.request` | request | Asks the daemon to do something. See [The host API](https://oxidepm.com/docs/adapter-protocol/host-api/). |
| `host.audit_note` | request | Writes a line to the audit log: `{"text": "..."}`. |
| `invoke.output` | notification | Streams output of a `command.invoke`: `{id, stream, text}`, with `stream` one of `stdout`, `stderr` or `status`. |
| `cancel` | notification | `{id}`. Accepted and ignored. |

The `provider.*` and `gate.*` method names are reserved. 0.6.0-rc.1 puts one of them to use, `provider.secret`.

## Secret provider

> **New in 0.6.0-rc.1.** 0.5.0 does not send this request.

An adapter that lists `provider.secret` in `provides.serves` of its manifest supplies the values of an app's [secret references](https://oxidepm.com/docs/configuration/environment-and-hooks/#secret-references) (`secret_env`). Only one enabled adapter may serve it; enabling a second one is refused with `E_ADAPTER_INVALID`.

The request goes from the daemon to the adapter only. Nothing can route to it: a `provider.secret` frame sent by an adapter is answered with `-32601`. When a person launches an app, the daemon sends one request for each variable, in the order of the variable names:

*provider.secret and its reply*

```text
daemon:  {"jsonrpc":"2.0","id":11,"method":"provider.secret","params":{"ref":"db.password","app_id":7,"app_name":"api"}}
adapter: {"jsonrpc":"2.0","id":11,"result":{"value":"example-secret-value"}}
```

A provider refuses with one of two errors:

*Refusals of provider.secret*

```text
adapter: {"jsonrpc":"2.0","id":11,"error":{"code":-32030,"message":"secret denied","data":{"code":"E_SECRET_DENIED"}}}
adapter: {"jsonrpc":"2.0","id":11,"error":{"code":-32031,"message":"secret unknown","data":{"code":"E_SECRET_UNKNOWN"}}}
```

- The adapter has 5 seconds for each reference, including the time it takes to become ready. A timeout or crash counts against it and the app is not started.
- `value` is UTF-8, from 6 to 8192 bytes, without a NUL byte. Anything else is a violation, and the launch fails with `E_ADAPTER_PROTOCOL`.
- The daemon reports a refusal with its own message, naming the app, the reference and the provider. The adapter's text is not passed on.
