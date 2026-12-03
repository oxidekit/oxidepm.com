# Permissions

What a manifest can ask for, and what the daemon enforces itself.

Source: https://oxidepm.com/docs/adapters/permissions/

An adapter declares what it needs in its manifest. The accepted grant sets what it can request from the daemon. Its process restrictions depend on the launcher and kernel, and the consent screen also shows disclosures such as outbound host names.

## The fields

- `host` (object): `level` is `read`, `lifecycle` or `admin`. `scope` is `all` or `opted-in`. Optionally `max_in_flight`, up to 128.
- `events` (list, default: none): The event families a service can receive. See [Events](/docs/adapter-protocol/events/) for version-specific families and the separate live log grant. A tool receives no events.
- `env_pass` (list, default: none): Names of environment variables the adapter receives from the daemon's environment. Nothing else is passed.
- `connect_env_socket` (list, default: none): Names from `env_pass` whose values are Unix sockets the adapter may connect to, such as an ssh agent. On each launch, a variable that is set must name a socket owned by the daemon's user and outside its data directory, or the adapter is not started. An unset variable adds nothing.
- `network` (object): `mode` is `none` or `outbound`. `hosts` lists the hosts it says it uses, and `listen` the addresses it listens on.
- `fs` (object): `read` and `write` are lists of paths. `$STATE` is the adapter's own state directory. `$CWD` is the directory you run one of a `tool`'s commands from. `any` means any path.
- `spawn` (object): `mode` is `none`, `named` (with `names`) or `any`.
- `memory_mb` (number, default: 128): A memory ceiling, at most 512.
- `requires_enforcement` (list, default: none): Things the OS must enforce, or the adapter is not enabled: `network`, `fs_write`, `fs_read`, `spawn`.

## What the host level allows

`read` makes safe requests: `status`, `show`, `describe`, `logs` and the daemon's status. `lifecycle` also stops, restarts and reloads apps. `admin` also starts apps and makes the dangerous and global requests: `delete`, `flush`, `save`, `resurrect`. Changes are allowed only on unprotected apps. With scope `opted-in`, changes also require the app to list the adapter under `adapters`. A host grant can allow reads of protected apps, including apps without that opt-in. `kill`, changing policy markers and revealing environment values are a person's, whatever the grant.

## Who enforces what

| Layer | What it enforces |
|---|---|
| The daemon | The host level and scope, the markers, the audit log, the rate limits, the size and rate limits of the protocol, what is in an event, and literal environment-value filtering on bounded non-human log reads. The daemon applies these rules to requests it classifies as adapter requests. |
| The operating system | Which files it can read and write, which programs it can start, and its system calls. On Linux, through Landlock and seccomp. See [The sandbox](https://oxidepm.com/docs/adapters/sandbox/). |
| You | What you accepted on the consent screen. The list of hosts an adapter says it connects to is shown, but it is not enforced per host. Local Unix sockets (a session bus, an ssh agent) may also stay reachable; see [The sandbox](https://oxidepm.com/docs/adapters/sandbox/). |

## What an update may change

An update that asks for more than the installed version, in any field, shows what grew (`[GROWS]` in the list and a `Grows` section) and needs a new acceptance. Asking for less never needs one.

## Environment values in events

Lifecycle events omit app commands, arguments, working directories, environments, hooks and log lines. Bounded host API log reads filter known literal environment values. See [Host API log reads](https://oxidepm.com/docs/adapter-protocol/host-api/#logs-and-size). Live log delivery in 0.5.0-rc.4 requires a separate approved grant and explicit [app opt-in](https://oxidepm.com/docs/adapter-protocol/events/#live-app-logs).
