# Rails 8 from a Procfile

Run web, CSS and jobs of a Rails 8 app from its Procfile.dev. OxidePM 0.5.0 or later, no adapters.

Source: https://oxidepm.com/docs/recipes/rails-8-procfile/

## What you need

- **OxidePM 0.5.0 or later** on Linux. No adapters.
- An existing Rails 8 app with Puma, Tailwind CSS and Solid Queue set up for development. The [recipe's container demo](https://github.com/oxidekit/oxidepm/blob/prod/docs/recipes/rails-8-procfile.md) used Rails 8.0 and Ruby 3.4, with separate SQLite databases for app data and the queue.

The examples use a project directory named `shop`. Work from it with ports 3000, 3100 and 3200 free and no `oxidepm.config.toml` yet. Set `OXIDEPM_HOME` to the absolute path of a fresh, private directory with mode 700, keep that path for the second terminal, and clear `OXIDEPM_SOCKET` if you have it set, so that the commands use the daemon of this walkthrough.

## Describe the processes

Put these entries in `Procfile.dev`:

*Procfile.dev*

```text
web: bin/rails server
css: bin/rails tailwindcss:watch[always]
jobs: bin/jobs
```

OxidePM gives a supervised command a closed standard input. `watch[always]` is what keeps Tailwind running then.

## Preview, then start

*Preview*

```sh
oxidepm import procfile --stdout
```

This prints the TOML without writing a file. Check the names and ports. `Procfile.dev` starts at port 3000 and each entry adds 100, and every app gets its port in `PORT`. Only Puma listens here.

| App | `PORT` |
|---|---|
| `shop-web` | 3000 |
| `shop-css` | 3100 |
| `shop-jobs` | 3200 |

*Import and start*

```sh
oxidepm import procfile
oxidepm start oxidepm.config.toml
oxidepm status --json
```

The import writes the config next to the Procfile and tags all three apps `shop`. Wait for the `state` of each app to read `running` in the JSON status, then open a route your app serves on port 3000.

## Read logs and restart the worker

*Jobs log*

```sh
oxidepm logs shop-jobs --lines 100 --json
```

Ruby can buffer standard output when it writes to a pipe. If your own code prints there, set `$stdout.sync = true`.

*Restart one app*

```sh
oxidepm restart shop-jobs
oxidepm status --json
```

Each entry is supervised on its own: the jobs process gets a new PID while web and CSS keep theirs, and a crashed worker is started again while Puma keeps serving. If your stack needs one exit to stop the others, you have to arrange that yourself.

With the demo's `PingJob`, this finds the lines for finished jobs:

*Filter the log*

```sh
oxidepm logs shop-jobs --lines 100 --json --grep "Performed PingJob"
```

## Come back later

Close the terminal and open another one. The daemon keeps running. Set `OXIDEPM_HOME` to the same path and look again.

*A new terminal*

```sh
oxidepm status --json
oxidepm logs shop-jobs --lines 100 --json
```

## Stop the project

*Stop*

```sh
oxidepm stop @shop
oxidepm status --json
```

All three rows should read `stopped`. OxidePM sends `SIGTERM` and allows each app up to 10 seconds before `SIGKILL`. The registrations and the config file stay. To undo the setup, `oxidepm delete @shop` removes the registrations; delete the generated `oxidepm.config.toml` yourself.

See [the config file](https://oxidepm.com/docs/configuration/config-file/) for what the import writes into.
