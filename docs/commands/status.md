# status and show

Read what is running: the table, the extra columns, one app in detail and the daemon itself.

Source: https://oxidepm.com/docs/commands/status/

## status

*Terminal output of oxidepm status*

```text
$ oxidepm status
ID  NAME  STATUS  ↺   CPU    MEM  UPTIME  PID  MODE
 1  db    online  0  0.0%   7.9M      2s  125  cmd
 2  api   online  0  0.0%  21.6M      2s  126  cmd
 3  web   online  0  0.0%     0B      0s  252  cmd
```

The columns are:

| Column | Meaning |
|---|---|
| `ID` | The app's id. |
| `NAME` | The name. |
| `STATUS` | One of the [states](https://oxidepm.com/docs/configuration/restarts/). The table calls a running app `online`. |
| `↺` | Restarts. |
| `CPU`, `MEM` | Sampled from the app's first process. |
| `UPTIME` | Time since the launch. |
| `PID` | The process id, or `-` when it is not running. |
| `MODE` | The runtime. |

## status --more

*Terminal output of oxidepm status --more*

```text
$ oxidepm status --more
ID  NAME  STATUS  ↺  UPTIME  PID  MODE  PORT  POLICY      CWD
 1  db    online  0      2s  125  cmd      -  protected   /demo/project
 2  api   online  0      2s  126  cmd      -  ai-control  /demo/project
 3  web   online  0      0s  252  cmd      -  ai-control  /demo/project
```

`--more` drops `CPU` and `MEM` and adds `PORT`, `POLICY` (`-`, `protected`, `ai-control`, or both) and `CWD`. The working directory is shortened from the left.

## status --daemon

*Terminal output of oxidepm status --daemon*

```text
$ oxidepm status --daemon
audit log:    ok
agent socket: bound
sandbox:      landlock abi 11 (restricts unix connect), seccomp, ptrace_scope 1 (launcher installed)
```

`--daemon` shows how the daemon itself is: whether the audit log is `ok` or `degraded`, whether the agent socket is bound, what the [sandbox](https://oxidepm.com/docs/adapters/sandbox/) can enforce on this machine, the state of each enabled adapter, and warnings, for example about an app whose runtime adapter is not enabled.

## show

```sh
oxidepm show api
oxidepm show api --reveal
```

`show` prints one app in detail: its state, command, working directory, arguments and last exit code. Environment values show as `<redacted>` and scripts as `<set>`. `--reveal` prints them, and the daemon writes a line to its log each time. It is a dangerous request, so an AI actor cannot make it.

`describe <name>` takes the name or id of an app that is already registered, and shows the command that would run for it, without starting anything. It does not take a file or a command to be started.
