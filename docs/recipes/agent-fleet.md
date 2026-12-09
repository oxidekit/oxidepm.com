# Run an agent fleet safely

Alerts, a hold on login loops, a roadmap with evidence and reversible clean-up. Needs 0.6.0 and five adapters built from source.

Source: https://oxidepm.com/docs/recipes/agent-fleet/

> **New in 0.6.0.** This walkthrough is published with OxidePM 0.6.0, which `oxidepm update` and the install script install. [Upgrade](https://oxidepm.com/docs/getting-started/upgrade/) shows how to move from an earlier release.

## What you need

- **OxidePM 0.6.0 or later** on Linux (x86_64 or aarch64, glibc).
- **Five adapters built from source:** `sentinel`, `explainer`, `ledger`, `artifacts` and `ui-web`, from the [adapters repository](https://github.com/oxidekit/oxidepm-adapters#preview-adapters). The first four are preview adapters and are not in the release bundle. `ui-web` is bundled, but this walkthrough imports your own build of it like the others.
- **A kernel with Landlock ABI 9 or later.** Some of these adapters require network enforcement, and a self-built adapter does not get it on an older kernel. `oxidepm status --daemon` shows the ABI; see [The sandbox](https://oxidepm.com/docs/adapters/sandbox/).
- **Tools:** Bash, `jq`, Python 3, `script` and `sha256sum`. Port 9615 on loopback must be free.

Set `OXIDEPM_HOME` to a fresh directory and start `oxidepmd` with that home. Point `ADAPTERS_DIR` at a directory that holds, for each of the five names, `<name>.tar.gz` (the archive with `manifest.json` and the program) and `<name>.sha256` (the digest alone). The bundle tool puts a version in the archive name and lists digests in `SHA256SUMS`, so copy the files under these names. Run the blocks in order, in one Bash shell, outside `OXIDEPM_HOME`.

The commands are the ones in the [recipe in the adapters repository](https://github.com/oxidekit/oxidepm-adapters/blob/main/docs/recipes/agent-fleet.md), where a container test runs them. They use demo names, a demo key and demo thresholds.

## What you get

- Sentinel reports a problem when it is new, gets worse or is resolved, not on every poll.
- A lane that keeps asking you to log in is stopped and held, and the other lanes keep running.
- Ledger keeps a roadmap in a hash-chained journal where progress needs a new evidence link.
- Artifacts hashes files, leaves protected paths out of clean-up plans and moves files aside only after you approve, so they can be restored.
- Explainer collects evidence without raw log lines. A model is optional and off by default.

## Import and enable the adapters

Each adapter has its own sandbox profile and grant. Review a grant with `oxidepm adapter info <name>` before you accept its fingerprint.

| Adapter | What its grant allows |
|---|---|
| `sentinel` | Lifecycle, live log, approval and admission access for opted-in apps (explicit consent). Reads its state directory, `/proc/loadavg` and `/proc/meminfo`, writes its state directory. May connect to the session bus socket named in `OXIDEPM_SESSION_BUS`, if you set it. No network, starts no programs. |
| `explainer` | Read access to the daemon for opted-in apps. Reads and writes its state directory. Outbound network, so that it can reach a model on loopback, or `api.anthropic.com` if you turn on the remote provider. Receives `OXIDEPM_EXPLAINER_API_KEY` from the daemon's environment. Starts no programs. |
| `ledger` | Read access to the daemon for opted-in apps. Reads and writes its state directory only. No network, starts no programs. |
| `artifacts` | Read access to the daemon for opted-in apps. Reads and writes its state directory and the directory you run it from. No network, starts no programs. |
| `ui-web` | Lifecycle access for opted-in apps. Reads and writes its state directory. Listens on `127.0.0.1:9615` behind an API key and a host check, and may make outbound connections (no hosts named). Dashboard controls start disabled. |

*Import, configure and enable*

```sh
state_root="${OXIDEPM_HOME:?Set OXIDEPM_HOME}/adapters/state"
adapters_dir="${ADAPTERS_DIR:?Set ADAPTERS_DIR}"
work="$(pwd -P)/fleet-demo"
mkdir -p "$work"

for name in sentinel explainer ledger artifacts ui-web; do
    digest=$(cat "$adapters_dir/$name.sha256")
    extra=()
    if [ "$name" = "ui-web" ]; then
        extra=(--allow-reserved-name)
    fi
    oxidepm adapter import "$adapters_dir/$name.tar.gz" --sha256 "$digest" "${extra[@]}" >/dev/null
    oxidepm adapter info "$name" >/dev/null
done

mkdir -p "$state_root/sentinel" "$state_root/ui-web"
cat > "$state_root/sentinel/config.toml" <<EOF
poll_interval_secs = 1
debounce_ms = 0
rate_limit_secs = 0

[login_breaker]
apps = ["alpha", "beta", "gamma"]
count = 3
window_minutes = 1
hold_secs = 120

[rules.disk]
threshold = 999999999

[rules.disk.mounts."$work"]
EOF

cat > "$state_root/ui-web/config.toml" <<'EOF'
listen = "127.0.0.1:9615"
key = "fleet-demo-key-0123456789-abcdef"
controls = false
EOF

for name in sentinel explainer ledger artifacts ui-web; do
    fp=$(oxidepm --json adapter info "$name" | jq -er '.fingerprint')
    oxidepm adapter enable "$name" --accept "$fp" >/dev/null
done

for name in sentinel explainer ledger ui-web; do
    for _ in $(seq 1 30); do
        if oxidepm --json adapter info "$name" | jq -e '.enabled and .state == "ready"' >/dev/null; then
            break
        fi
        sleep 0.2
    done
done
echo "adapters ready"
```

It prints:

```text
adapters ready
```

## Start three lanes

Each lane opts into Sentinel's live logs and the dashboard. `alpha` waits for a trigger file before it prints login prompts.

*Three lanes*

```sh
cat > "$work/alpha.sh" <<'EOF'
#!/bin/sh
printf '%s\n' 'alpha started'
while [ ! -f trigger-login ]; do sleep 0.1; done
printf '%s\n' \
    'Waiting for authentication' \
    'Waiting for authentication' \
    'Open this URL: https://example.invalid/login'
exec sleep 120
EOF

cat > "$work/idle.sh" <<'EOF'
#!/bin/sh
exec sleep 120
EOF

chmod +x "$work/alpha.sh" "$work/idle.sh"

cat > "$work/oxidepm.config.toml" <<EOF
[[apps]]
name = "alpha"
binary = "./alpha.sh"
cwd = "$work"
restart = "never"

[apps.adapters.sentinel]
log_stream = true

[apps.adapters.ui-web]

[[apps]]
name = "beta"
binary = "./idle.sh"
cwd = "$work"
restart = "never"

[apps.adapters.sentinel]
log_stream = true

[apps.adapters.ui-web]

[[apps]]
name = "gamma"
binary = "./idle.sh"
cwd = "$work"
restart = "never"

[apps.adapters.sentinel]
log_stream = true

[apps.adapters.ui-web]
EOF

oxidepm start "$work/oxidepm.config.toml" >/dev/null
for _ in $(seq 1 30); do
    running=$(oxidepm status --json | jq '[.apps[] | select(.state == "running")] | length')
    if [ "$running" = "3" ]; then
        break
    fi
    sleep 0.2
done
oxidepm status --json | jq -r '.apps | sort_by(.name)[] | "\(.name): \(.state)"'
```

It prints:

```text
alpha: running
beta: running
gamma: running
```

## Trip the login-loop breaker

Three login prompts within one minute make Sentinel place a timed hold on `alpha` and stop only that app's process group.

*Trigger the breaker*

```sh
for _ in $(seq 1 30); do
    if oxidepm --json sentinel status | jq -e '.result.source == "ready"' >/dev/null; then
        break
    fi
    sleep 0.2
done

touch "$work/trigger-login"
for _ in $(seq 1 50); do
    state=$(oxidepm status --json | jq -r '.apps[] | select(.name == "alpha") | .state')
    if [ "$state" = "stopped" ]; then
        break
    fi
    sleep 0.2
done
oxidepm status --json | jq -r '.apps | sort_by(.name)[] | "\(.name): \(.state) hold=\(.hold_reason // "none")"'
```

It prints:

```text
alpha: stopped hold=Sentinel login circuit breaker
beta: running hold=none
gamma: running hold=none
```

## See the disk alert

The demo sets the disk threshold absurdly high so that the alert fires at once. `...` in the expected output stands for text that varies.

*Disk alert*

```sh
for _ in $(seq 1 30); do
    if oxidepm --json sentinel items | jq -e '.result | any(.kind == "disk")' >/dev/null; then
        break
    fi
    sleep 0.2
done
oxidepm --json sentinel items | jq -r '.result[] | select(.kind == "disk") | "\(.kind): \(.severity)"'
```

It prints:

```text
disk: ...
```

## Answer a question in the dashboard

A question written to the dashboard's sources is answered over its API. An answer needs the API key and a single-use confirmation token.

*Ask and answer*

```sh
sources="$state_root/ui-web/sources"
mkdir -p "$sources"
chmod 0700 "$sources"
now_iso=$(date -u +%Y-%m-%dT%H:%M:%SZ)
printf '{"id":"ship-mode","kind":"choice","text":"Which profile?","options":["debug","release"],"recommended_default":"release","timeout_secs":300,"asked_by":"fleet","asked_at":"%s"}\n' "$now_iso" > "$sources/questions.jsonl"
chmod 0600 "$sources/questions.jsonl"

python3 - <<'PY'
import http.client, json

KEY = "fleet-demo-key-0123456789-abcdef"

def req(method, path, body=None, token=None):
    headers = {"X-API-Key": KEY}
    if token is not None:
        headers["X-OXD-Confirm"] = token
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection("127.0.0.1", 9615, timeout=10)
    conn.request(method, path, None if body is None else json.dumps(body), headers)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, json.loads(data)

s1, _ = req("POST", "/api/questions/ship-mode/answer", {"answer": "release"})
assert s1 == 403, s1
s2, conf = req("POST", "/api/confirm")
assert s2 == 200, s2
s3, ans = req("POST", "/api/questions/ship-mode/answer", {"answer": "release"}, token=conf["confirm"])
assert s3 == 200, s3
print(f"unconfirmed={s1} confirmed={s3} actor={ans['data']['answered_by']}")
PY
```

It prints:

```text
unconfirmed=403 confirmed=200 actor=human:web
```

## Move a roadmap row with evidence

Ledger refuses a step change that has no new evidence link.

*Evidence-backed progress*

```sh
now_ms=$(( $(date +%s) * 1000 ))
sha_init=$(printf 'init-check' | sha256sum | awk '{print $1}')
sha_pass=$(printf 'gate-pass' | sha256sum | awk '{print $1}')

row=$(jq -cn --argjson ts "$now_ms" --arg sha "$sha_init" '{
  id: "packaging",
  title: "Build release packages",
  group: "Release",
  stage: "Build",
  weight: 4,
  steps: 4,
  state: "running",
  detail_public: "Linux x86_64 binaries built",
  detail_private: "internal-note-do-not-export",
  locked: false,
  updated_by: "operator",
  updated_at: $ts,
  depends_on: [],
  evidence: [{kind: "gate", ref: "init.json", checksum: $sha}],
  feeder: null,
  last_moved: $ts
}')
oxidepm ledger add release "$row" >/dev/null

no_ev=$(printf '%s\n' "$row" | jq -c '.steps = 8')
if oxidepm ledger set release "$no_ev" >/dev/null 2>&1; then
    echo "unexpected-accept"
else
    echo "evidence-less move refused"
fi

with_ev=$(printf '%s\n' "$row" | jq -c --arg sha "$sha_pass" '.steps = 8 | .evidence += [{kind: "gate", ref: "pass.json", checksum: $sha}]')
oxidepm ledger set release "$with_ev" >/dev/null
oxidepm --json ledger show release | jq -r '.result | "percent=\(.percent) steps=\(.rows[0].steps)"'
oxidepm --json ledger verify release | jq -r '.result | "verified=\(.verified) records=\(.records)"'
```

It prints:

```text
evidence-less move refused
percent=80 steps=8
verified=true records=2
```

## Feed a status bar

Ledger and Sentinel can each print one line of JSON for a bar widget. The public Ledger export leaves out private details.

*Bar feeds*

```sh
bar=$(oxidepm ledger export release --format bar)
printf '%s\n' "$bar" | jq -r '"ledger_bar=\(.text) class=\(.class) pct=\(.percentage)"'
if printf '%s\n' "$bar" | grep -q 'internal-note-do-not-export'; then
    echo "private-leaked"
else
    echo "private-omitted"
fi
oxidepm sentinel bar | jq -r '"sentinel_bar_class=\(.class) open=\(.unresolved)"'
```

It prints:

```text
ledger_bar=release 80% class=ok pct=80
private-omitted
sentinel_bar_class=...
```

## Write a morning report

The report lists progress, moves and stale rows over a time window. No model is involved.

*Report*

```sh
oxidepm ledger report release --since 24h | head -n 1
oxidepm --json ledger report release --since 24h --format json | jq -r '.result | "moved=\(.moved_rows.items | length) now=\(.road.percent_now)"'
```

It prints:

```text
# Ledger report
moved=2 now=80
```

## Clean up files you can restore

Artifacts hashes the files, keeps the protected path out of the plan and waits for an approval before it moves anything.

> **Demo shortcuts.** The block ages the demo manifest so that a one-day rule applies at once, and it types `approve` for you through `script` so that it can run unattended. Do neither with real files: run `oxidepm approvals approve ID` yourself and read what you approve.

*Plan, approve, apply, restore*

```sh
art_root="$work/artifacts-root"
mkdir -p "$art_root/keep" "$art_root/scratch"
printf 'evidence bytes\n' > "$art_root/keep/report.txt"
printf 'old log bytes\n' > "$art_root/scratch/old.log"

(
    cd "$art_root"
    oxidepm artifacts root add demo >/dev/null
    oxidepm artifacts add --root demo keep/report.txt scratch/old.log --class logs >/dev/null
    oxidepm artifacts protect add "$art_root/keep" --reason "keep evidence" >/dev/null
    oxidepm artifacts retention set logs --min-age-days 1 --root demo >/dev/null
)

# Age the fixture manifest so the 1-day retention rule selects scratch/old.log.
python3 - "$state_root/artifacts/manifests/demo" <<'PY'
import hashlib, json, pathlib, sys
d = pathlib.Path(sys.argv[1])
journal = d / "manifest.jsonl"
out, prev, count = [], None, 0
for line in journal.read_text().splitlines():
    entry = line[len('{"entry":'):line.rfind(',"sha256":')]
    val = json.loads(entry)
    entry = entry.replace(f'"created":{val["row"]["created"]}', '"created":0', 1)
    entry = entry.replace(f'"previous_sha256":{json.dumps(val["previous_sha256"])}', f'"previous_sha256":{json.dumps(prev)}', 1)
    sha = hashlib.sha256(entry.encode()).hexdigest()
    rec = f'{{"entry":{entry},"sha256":"{sha}"}}\n'
    prev = hashlib.sha256(rec.encode()).hexdigest()
    out.append(rec)
    count += 1
journal.write_text("".join(out))
(d / "manifest.head").write_text(json.dumps({"records": count, "sha256": prev}))
PY

(
    cd "$art_root"
    plan_json=$(oxidepm --json artifacts prune plan --root demo)
    plan_id=$(printf '%s\n' "$plan_json" | jq -er '.result.plan_id')
    printf '%s\n' "$plan_json" | jq -r '.result.entries | map(.path) | join(",")'
    approval_id=$(oxidepm --json artifacts prune request "$plan_id" --root demo | jq -er '.result.approval.id')
    printf 'approve\n' | script -qec "oxidepm approvals approve $approval_id" /dev/null >/dev/null
    oxidepm --json artifacts prune apply "$plan_id" "$approval_id" --root demo | jq -r '.result | "moved=\(.moved)"'
    oxidepm --json artifacts restore "$plan_id" scratch/old.log --root demo | jq -r '.result | "restored=\(.restored)"'
    cat scratch/old.log
)
```

It prints:

```text
scratch/old.log
moved=1
restored=1
old log bytes
```

## Limits to keep in mind

- **Policy, not a wall, for the same Linux user.** The daemon's actor policy keeps AI callers on the agent socket away from operator commands, approval decisions, locked ledger rows and changes to protected apps. Any process that runs as the same user as `oxidepmd` can still reach the files and the main socket. Run untrusted agents as another user or in a container.
- **Model suggestions are not proof.** If you turn a model on, every answer is labelled `Model suggestion, unverified.` and Explainer has no grant to act on apps. By default its client accepts only a loopback address. The one other destination is `api.anthropic.com`, and only after you turn on the [remote provider](https://github.com/oxidekit/oxidepm-adapters/blob/v0.6.0/explainer/README.md#remote-provider). The kernel does not enforce the host list.
- **Passwords are never read.** Sentinel checks only whether the keyring is locked.
- **Quarantine does not free disk space.** Pruned files stay in `.oxidepm-quarantine` on the same file system until you remove them yourself.
- **Dashboard controls are off by default.** When on, they cover `stop-tree` and `requeue` only.

The local model setup is described in the [source recipe](https://github.com/oxidekit/oxidepm-adapters/blob/main/docs/recipes/agent-fleet.md); it needs a model server of your own and is not part of the container test.
