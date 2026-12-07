# OxidePM and systemd

Where systemd is enough, where a process manager is easier, and how the two work together.

Source: https://oxidepm.com/docs/compare/oxidepm-and-systemd/

## In short

systemd manages Linux units at the system and user levels. OxidePM runs a per-user daemon for app supervision on Linux (x86_64 and aarch64, glibc). You can use systemd to start the OxidePM daemon at boot and let OxidePM supervise selected apps. [systemd source and manuals](https://github.com/systemd/systemd) · [Set up OxidePM at boot](https://oxidepm.com/docs/getting-started/reboot/)

## Services and isolation

systemd can order units, apply service cgroup resource controls, start services through socket activation and configure readiness and watchdog signals. Services that implement the notify protocol can tell systemd when startup or a reload completes. Unit options and service cooperation determine how a restart or reload affects traffic. [systemd service manual](https://www.freedesktop.org/software/systemd/man/systemd.service.html) · [Readiness notifications](https://www.freedesktop.org/software/systemd/man/sd_notify.html)

OxidePM launches apps as its daemon user, signals an app's process group on stop and supports HTTP, TCP and script health checks. A child that leaves the process group falls outside normal group signalling. The app manager can restart an app when a memory or uptime limit is reached. These controls target apps in its registry. [Restarts and states](https://oxidepm.com/docs/configuration/restarts/)

| | systemd | OxidePM |
|---|---|---|
| What you operate | System or user units | Apps in a per-user daemon's registry |
| How an app is described | A service unit, with unit-level configuration | One config file for a group of apps, or flags to `oxidepm start` |
| Stopping a service or app | Can signal a service's control group, depending on `KillMode=` | Signals the app's process group |
| Resource controls | Unit cgroups can apply CPU and memory controls | App memory and uptime limits can trigger a restart |
| Logs | Can route service output to the journal | Per-app files with size rotation |
| Startup ordering | Unit ordering and dependency directives | `depends_on` for apps in the daemon's registry |
| Health and readiness | Services can report readiness and send watchdog notifications | HTTP, TCP or script probes |

## Agent access

OxidePM adds an agent socket and checks the tier, the named app and its policy markers before applying a change. The policy covers requests classified as AI. A process under the daemon's Linux UID can reach the main socket and local state. To give an agent OS-level isolation, use a separate UID or a container limited to the agent socket. [Agent connections](https://oxidepm.com/docs/ai-safety/agent-connections/)

## Using them together

Run `oxidepm startup systemd` to generate the boot configuration for the OxidePM daemon. Follow the printed setup steps and save the apps that should return after a reboot. Keep apps that already have a systemd service under that service, and run each app under one supervisor. [Survive a reboot](https://oxidepm.com/docs/getting-started/reboot/)

For measured OxidePM idle memory, start latency, crash recovery and soak numbers with raw JSON data (systemd was not measured on that host), see [Measured performance](https://oxidepm.com/benchmarks/).

Next: [OxidePM and PM2](https://oxidepm.com/docs/compare/oxidepm-and-pm2/).
