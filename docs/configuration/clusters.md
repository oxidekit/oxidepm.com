# Clusters

Run several instances of one app, with a port for each.

Source: https://oxidepm.com/docs/configuration/clusters/

```sh
oxidepm start ./server -i 4 --port 3000
```

or in a config file:

*oxidepm.config.toml*

```toml
[[apps]]
name = "web"
mode = "node"
script = "server.js"
instances = 4
port = 3000
```

## The shape of a cluster

A cluster is a parent (`web`, with no process) and one app per instance (`web-0`, `web-1`, and so on). There are at most 256 instances. Instance `i` gets port `port + i`, or the start of `port_range` plus `i`. The range must hold every instance, and `port` and `port_range` together are refused.

## Starting and stopping

- The cluster is created all at once. A name that is already taken (`web-1` included) refuses the start with `E_APP_EXISTS` and writes nothing. If an instance cannot launch on the first start, the whole cluster is deleted again and the instance's error is returned.
- Starting a cluster that exists starts only the instances that are at rest: after `stop web-1`, `start web` brings back `web-1` and leaves the others running.
- `start` cannot change the number of instances (`E_INVALID_SPEC`). In 0.5.0, delete and recreate. From 0.6.0-rc.1, `oxidepm scale` changes it for a cluster ([below](#change-the-number-of-instances)). Switching between a single app and a cluster still means deleting and recreating, which includes starting an existing single app with more than one instance, or an existing cluster with one.
- `delete web` removes the parent and all instance rows in one transaction, before any instance is stopped.
- A tag or `all` that matches a cluster and its instances acts on the cluster once. `web-1` by name acts on that instance only.

## Change the number of instances

> **New in 0.6.0-rc.1.** 0.5.0 has no `scale` command. [Upgrade](https://oxidepm.com/docs/getting-started/upgrade/) shows how to get the release candidate.

```sh
oxidepm scale web 4
oxidepm scale web 2
oxidepm --dry-run scale web 4
```

`oxidepm scale <cluster> <n>` adds or removes instances without recreating the cluster. It works on clusters only; a single app is refused. `n` is from 1 to 256, and instance 0 is never removed. With `port_range`, `n` cannot be larger than the range; with `port`, the last port must still be a valid port number.

- **Scaling up** creates the new instances with their ports. They take the cluster's policy markers and desired state, so a stopped cluster gets stopped instances. A running cluster starts them and waits for each to reach `running` (health check passed, or started when there is none) for up to the longer of 60 seconds and twice `start_period` plus `interval` times `retries`, at most 600 seconds.
- **A failed scale-up is reported, not rolled back.** If a new instance fails its health check, exits with an error or does not reach `running` in time, the command returns an error that names it. The cluster keeps its new size so that you can look at the instance; `oxidepm scale <cluster> <old>` goes back. A failure before the process starts, such as a name collision or a log path that cannot be written, does roll back.
- **Scaling down** removes the highest numbered instances first, each stopped the normal way (`kill_timeout`) before it is deleted. If one cannot be stopped, no further instance is removed, and the answer says how many already were.
- A launch hold on the cluster refuses a scale-up that would start processes, but not a scale-down. The new count is stored and written by `save`.
- `--dry-run` shows the old and new count, the names and ports to add or the names to remove in order, and any refusal. It starts, stops and writes nothing.
- For an AI actor, `scale` is a caution request: the cluster must be marked `ai_control`, not `protected`, and be named directly. A cluster of an app that uses `secret_env` ([secret references](https://oxidepm.com/docs/configuration/environment-and-hooks/#secret-references)) can only be scaled by a person.

## Policy

The markers `protected` and `ai_control` of a cluster apply to every instance. An instance created later takes the markers of its cluster. An instance can be set on its own, but it counts as protected when its cluster is, and as open to AI control only when both are.
