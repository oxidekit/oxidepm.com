# OxidePM and PM2

What each process manager is for, where each is the better choice, and the real differences.

Source: https://oxidepm.com/docs/compare/oxidepm-and-pm2/

## In short

PM2 manages Node.js applications and can also start other scripts or programs. OxidePM supervises apps on Linux (x86_64 and aarch64, glibc), with a Rust CLI and daemon, separate runtime adapters, and a daemon policy for agent requests. [PM2 source and command overview](https://github.com/Unitech/pm2)

## Cluster and reload behavior

PM2's Node.js cluster mode lets workers share a listening port. It can replace workers during a reload, waits for listening or a configured readiness signal, and can fall back to a regular restart on timeout. Graceful shutdown depends on the app handling its shutdown signal and draining work. [PM2 cluster mode](https://pm2.keymetrics.io/docs/usage/cluster-mode/) · [PM2 graceful start and shutdown](https://pm2.keymetrics.io/docs/usage/signals-clean-restart/)

OxidePM 0.5.0 and later replace cluster instances one at a time on `reload`. Each instance can receive a separate port. The [reload guide](https://oxidepm.com/docs/configuration/restarts/#reload) covers the external router, readiness and restart fallback.

## Configuration and operation

PM2 defines apps in an ecosystem file and supports settings such as `interpreter`, `watch` and `cron_restart`. In OxidePM, use a TOML, YAML or JSON [config file](https://oxidepm.com/docs/configuration/config-file/). File watching uses the [watch adapter](https://oxidepm.com/docs/commands/other-commands/#file-watching), and cron restarts use `restart_cron`. [PM2 ecosystem file](https://pm2.keymetrics.io/docs/usage/application-declaration/)

OxidePM app policy applies to requests classified as AI. Agents can ask for permitted reads and can stop, restart, reload or scale named apps that opt in to AI control and are unprotected. A process under the daemon's Linux UID can reach the main socket and local state. See [Safe use with AI agents](https://oxidepm.com/docs/ai-safety/safe-use/) and [what the audit log covers](https://oxidepm.com/docs/ai-safety/audit-log/).

| | PM2 | OxidePM |
|---|---|---|
| Apps | Node.js apps and other scripts or executables via the ecosystem file | Executables via `cmd`. Bundled runtime adapters for Node.js, Python, Go and Rust |
| Readiness | Node.js listen notification or `wait_ready` with an explicit application signal | HTTP, TCP or script health checks |
| Restart scheduling | `cron_restart` | `restart_cron` |
| Boot | `pm2 startup` and `pm2 save` | `oxidepm startup systemd`, `save` and `resurrect` |
| Terminal monitor | `pm2 monit` | Core `oxidepm top` and `oxidepm monit` from the `ui-tui` adapter |
| Licence | AGPL-3.0 | Apache-2.0 |

## Moving from PM2

Translate the app definitions from your ecosystem file into an [OxidePM config file](https://oxidepm.com/docs/configuration/config-file/). Use the [Node.js runtime adapter](https://oxidepm.com/docs/getting-started/install/#runtimes) for Node.js app modes.

| PM2 | OxidePM |
|---|---|
| `pm2 start app.js` | `oxidepm start app.js` |
| `pm2 start ecosystem.config.js` | `oxidepm start oxidepm.config.toml` |
| `pm2 list` | `oxidepm status` |
| `pm2 logs api` | `oxidepm logs api -f` |
| `pm2 restart api` | `oxidepm restart api` |
| `pm2 reload api` | See [reload behavior by version](https://oxidepm.com/docs/configuration/restarts/#reload) |
| `pm2 stop api`, `pm2 delete api` | `oxidepm stop api`, `oxidepm delete api` |
| `pm2 save`, `pm2 resurrect` | `oxidepm save`, `oxidepm resurrect` |
| `pm2 startup` | `oxidepm startup systemd` |
| `pm2 monit` | `oxidepm monit` with the `ui-tui` adapter |

### Ecosystem file keys

Write the equivalent OxidePM fields in `[[apps]]`. OxidePM accepts TOML, YAML or JSON app config and has no PM2 ecosystem importer. This map covers common fields. [PM2 field reference](https://pm2.keymetrics.io/docs/usage/application-declaration/) · [OxidePM app fields](https://oxidepm.com/docs/configuration/apps/)

| PM2 | OxidePM |
|---|---|
| `name`, `cwd`, `env` | Same field names |
| `args` | `args` as an array of strings |
| `script` and `interpreter` | Choose an OxidePM `mode` and provide its `script` or configure a command |
| `instances` | `instances` with an explicit count. Configure ports per instance for listeners |
| `exec_mode: "cluster"` | Shared-listener semantics have no equivalent. Route to each instance's listener externally |
| `watch` | Configure the watch adapter for the app |
| `cron_restart` | `restart_cron` (UTC) |

Keep each app under one supervisor when running both managers on a host.

For measured OxidePM idle memory, start latency, crash recovery and soak numbers with raw JSON data (PM2 was not measured on that host), see [Measured performance](https://oxidepm.com/benchmarks/).

Next: [OxidePM and systemd](https://oxidepm.com/docs/compare/oxidepm-and-systemd/).
