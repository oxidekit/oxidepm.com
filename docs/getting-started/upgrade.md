# Upgrade

Update to a newer release with `oxidepm update`, and what it checks.

Source: https://oxidepm.com/docs/getting-started/upgrade/

## Update

```sh
oxidepm update                      # the latest release
oxidepm update --version 0.5.0    # a specific version
```

`oxidepm update` and the install script default to [0.5.0](https://github.com/oxidekit/oxidepm/releases/tag/v0.5.0).

To try the [signed pre-release](https://github.com/oxidekit/oxidepm/releases/tag/v0.6.0-rc.1), run `oxidepm update --version 0.6.0-rc.1`.

OxidePM 0.5.0 requires Linux. 0.4.0 was the last macOS release. If pacman or dpkg owns your installation, upgrade through the package manager.

Starting with 0.4.0-rc.4, `oxidepm update` authenticates the release before downloading the archive.

- The CLI verifies `checksums.txt.minisig` against its built-in [release signing keys](https://oxidepm.com/security/#release-signing). It refuses a missing or invalid signature and requires the trusted comment to match the exact release tag.
- The archive must have the exact filename `oxidepm-<target>.tar.gz` and match the SHA-256 listed for that name in the verified `checksums.txt`. The CLI then unpacks it safely.
- A running daemon is stopped, the files are replaced atomically with the old ones kept as `.pre-update`, and the new `oxidepm --version` is run. If that fails, everything is put back.
- A downgrade requires both `--version` and `--force`, and the requested release must be signed.

`oxidepm --dry-run update` performs the same verification, downloads and unpacks the archive in a private temporary directory, shows what it would replace and deletes the directory. Nothing is installed and no daemon is stopped.

The update installs the release bundle with all 13 adapters alongside the executables.

## Update bundled adapters

Restart the daemon after `oxidepm update`, then run `oxidepm adapter update --all` to update the adapters you imported from the release bundle.

When an installed bundled adapter already matches the current release, the command reports that it is up to date.

*Terminal output of oxidepm adapter update --all*

```text
$ oxidepm adapter update --all
✓ watch is up to date: 0.5.0 is installed and the newest release is 0.5.0
```

`oxidepm update` lists the bundled adapters you imported that have a newer version in the new release, and suggests `oxidepm adapter update --all`.

To update one adapter, run `oxidepm adapter update <name>`. If an update needs a broader grant, review the permissions and update that adapter with `--accept <fingerprint>`. See [Update bundled adapters](https://oxidepm.com/docs/adapters/import-and-enable/#update-bundled-adapters).

To add runtimes for the first time, run `oxidepm adapter import --bundled --tag runtime --enable --yes` to import and enable all four. See [Import from the release](https://oxidepm.com/docs/adapters/import-and-enable/#import-from-the-release) for the other adapters.

## Update adapters from the catalogue

An adapter imported by name from the [signed online catalogue](https://oxidepm.com/security/#adapter-catalogue) gets its updates from that catalogue. For example, if you installed `watch` with `oxidepm adapter import watch --enable`, run:

```sh
oxidepm adapter update watch
oxidepm adapter info watch
```

## Keep the CLI and daemon together

The CLI and the daemon must come from the same release. A config file is sent to the daemon as one `StartBatch` request, so `oxidepm start <config file>` needs a daemon of the same release.

## Upgrade from older releases

Releases before 0.4.0-rc.4 are unsigned. To upgrade from 0.3.x or from an earlier 0.4.0 release candidate, use the [manual verification and installation instructions](https://oxidepm.com/docs/getting-started/install/#verify-a-release-download).

### State from older releases

When upgrading from 0.3.2, keep a copy of your app configuration and stop the old daemon before installing. The new daemon uses `state.db` and a versioned `saved.json`. Start your apps from their configs and run `oxidepm save` to record the new state.
