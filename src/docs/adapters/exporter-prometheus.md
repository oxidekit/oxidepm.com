The exporter is a service adapter with read access only. On each scrape it asks the daemon for the status of the apps, at most once a second however many scrapers there are, and never touches them.

## Install it

On Linux, import the exporter from the signed online catalogue.

```sh
oxidepm adapter import exporter-prometheus --enable
```

To install offline, use the release bundle.

```sh
oxidepm adapter import --bundled exporter-prometheus --enable
```

Review the permissions at the prompt. If approval is deferred, use the printed `oxidepm adapter enable exporter-prometheus --accept <fingerprint>` command. The manifest asks for read access to status, to listen on `127.0.0.1:9616`, to read its own state directory, and for outbound network without naming any host. The consent screen marks outbound network `[BROAD]`. The exporter serves the Prometheus text format on `/metrics`. For a self-built archive, see [Import a self-built adapter](/docs/adapters/import-and-enable/#import-a-self-built-adapter).

```yaml title="prometheus.yml"
scrape_configs:
  - job_name: oxidepm
    static_configs:
      - targets: ["127.0.0.1:9616"]
```

## What it exports

```term cap="exporter-metrics" wrap="yes" label="Metrics served by the exporter"
```

Each per-app metric carries the labels `name`, `id` and `mode`, with label values escaped.

If the daemon cannot be asked (it is stopped, busy, or refused the request), the answer is HTTP 503 with only `oxidepm_up 0`, never an empty list that looks healthy.

## Configuration

An optional `config.toml` in the adapter's state directory, read when the adapter starts. Disable and enable it again after a change.

```toml title="config.toml"
listen = "127.0.0.1:9616"       # an IP address and a port; the default
key = "at least 16 characters"  # required for any address that is not loopback
```

- An address that is not loopback (`0.0.0.0` included) without a `key` is refused: the adapter listens nowhere, and `adapter info` shows why.
- With a key, every request needs `Authorization: Bearer <key>`, and so does a loopback bind that has a key.
- Without a key (loopback only), the `Host` header must be `localhost` or a loopback address with the port that is bound, so a web page whose name was re-pointed at `127.0.0.1` cannot read the metrics.
- There is no TLS. Put a proxy in front of it for anything but a trusted network.
- The sandbox lets the adapter bind the ports its manifest lists, which is 9616 as shipped. Another port needs a build whose manifest lists it, and a new consent at `enable`.
