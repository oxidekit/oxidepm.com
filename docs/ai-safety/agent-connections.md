# Agent connections

How the daemon decides who is asking, and the agent socket.

Source: https://oxidepm.com/docs/ai-safety/agent-connections/

## Who is asking

The daemon decides who is asking from the connection a request arrives on. What a client writes about itself is only a claim, and a claim can make a request stricter, never looser.

| Where the request comes in | Class | Label |
|---|---|---|
| `daemon.sock`, no claim | human | `cli` |
| `daemon.sock`, claim `human:<label>` | human | the label |
| `daemon.sock`, claim `ai:<label>` | ai | the label |
| `daemon.sock`, any other claim (`adapter:*` and `system:*` may never be claimed by a client, and a label must be 1 to 32 characters of `A-Z a-z 0-9 . _ -`) | ai | `invalid-claim` |
| `agent.sock`, whatever the claim | ai | the label of an `ai:<label>` claim, otherwise `agent` |

The CLI sends `OXIDEPM_ACTOR` as its claim:

```sh
OXIDEPM_ACTOR=ai:assistant oxidepm status
```

Set it on cooperating tools to label their requests. `OXIDEPM_SOCKET` selects the socket the CLI uses. The daemon classifies every connection on `agent.sock` as `ai`:

```sh
OXIDEPM_SOCKET=~/.oxidepm/agent.sock oxidepm status
```

## The agent socket

Both sockets are created in the data directory with mode 0600. The daemon checks the Linux peer UID. `agent_socket = false` in `daemon.toml` turns off the agent socket. It is tighter than the main socket:

- lines of at most 1 MiB,
- at most 32 connections at once (the 33rd is closed),
- a connection that is idle for 60 seconds is closed,
- a write the client does not read is abandoned after 10 seconds.

If it cannot be bound (a path that is too long, a file in the way), the daemon starts without it and says so in its log.

## What the daemon records

The daemon's diagnostic log identifies the actor, class and channel of requests. Read diagnostics are at debug level. [Audit records](https://oxidepm.com/docs/ai-safety/audit-log/) use separate files and rules. The lifecycle events of an app are credited to the actor of the request that caused them, or to `system:crash`, `system:limit`, `system:cron`, `system:health` and `system:resurrect` when the daemon acted on its own.

## What this gives and what it does not

- Agent policy applies to requests from the agent socket and to requests declared as AI.
- A process running under the daemon's Linux UID can reach the main socket and local state. Run untrusted agents under a separate UID for an OS boundary.
- A class decides what a request may do ([Permission tiers](https://oxidepm.com/docs/ai-safety/permission-tiers/)). A refused request is answered `E_POLICY_DENIED` or `E_PROTECTED`, the message names the actor, the request and the apps, and nothing changes.

To give a container access to OxidePM, bind-mount only `agent.sock` and point `OXIDEPM_SOCKET` at it. Use a UID mapping that can access the socket and keep the main socket and daemon data directory outside the container. Ensure the container has no other route to either.

## An adapter that starts the CLI

A process in an adapter's process tree that opens the daemon's main socket itself, for example the CLI started by the adapter, is handled as that adapter under its grant, whatever it claims. The daemon looks at the peer once, when the connection is accepted. A peer that cannot be looked at then is treated as an AI, not as a person.
