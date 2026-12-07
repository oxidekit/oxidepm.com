Most commands take `--json` and print JSON instead of a table.

```term cap="status-json" label="Terminal output of oxidepm --json status"
```

The response carries a `schema` version and an `apps` list. A running app has `"state": "running"`: the table calls it `online`.

## Other output

- `oxidepm --json show <name>` prints the same fields plus the command, working directory, arguments, `last_exit_code`, `healthy` and the two policy markers.
- `oxidepm --json <command> --dry-run` prints the plan: `op`, a `decision`, an `items` list with one entry per app (`id`, `name`, `action`, `detail`, `order`) and `warnings`.
- `oxidepm --json audit` prints one audit record per line.

An error is printed as text, with a non-zero exit code, in `--json` mode too. The stable `E_` code of an error is on the daemon's socket, in the audit log and in the adapter protocol; see [Error codes](/docs/commands/error-codes/).
