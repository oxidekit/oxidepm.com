# Agents without your keys

Run agents without giving them your keys or your sudo password. Needs 0.6.0-rc.1 and four preview adapters built from source.

Source: https://oxidepm.com/docs/recipes/agents-without-keys/

> **New in 0.6.0-rc.1.** This walkthrough is published with the 0.6.0-rc.1 release candidate. `oxidepm update` and the install script still install 0.5.0; [Upgrade](https://oxidepm.com/docs/getting-started/upgrade/) shows how to get the release candidate.

## Read the limits first

- `secrets` is **policy, not a wall while agents run as the same user**.
- `privilege-rules` is **worthless while an agent can read your sudo password or terminal, or run as you**.
- The network access of `repo` is limited by the adapter's own host list. The Linux kernel does not enforce it per host.
- `relay` is an approval step with an audit trail. Any process that runs as your user can call `tmux` itself.

For a real boundary, run the agent as another Linux user or in a container.

## What you need

- **OxidePM 0.6.0-rc.1** on Linux (x86_64 or aarch64, glibc).
- **Four preview adapters built from source:** `secrets`, `privilege-rules`, `repo` and `relay`, from the [adapters repository](https://github.com/oxidekit/oxidepm-adapters#preview-adapters). None of them is in the release bundle.
- **A kernel with Landlock ABI 9 or later.** These self-built adapters do not get the enforcement they require on an older kernel. `oxidepm status --daemon` shows the ABI; see [The sandbox](https://oxidepm.com/docs/adapters/sandbox/).
- **Tools:** Bash, `jq`, Python 3, `script`, Git and a `tmux` with `paste-buffer -S` (the container test uses 3.8).

This walkthrough does not use `secret_env`, the way to hand a secret to an app when it starts. That is described in [Environment and hooks](https://oxidepm.com/docs/configuration/environment-and-hooks/#secret-references).

The commands are the ones in the [recipe in the adapters repository](https://github.com/oxidekit/oxidepm-adapters/blob/main/docs/recipes/agents-without-keys.md), where a container test runs them with stand-ins. To run them yourself, provide the same things:

| Setting | What the blocks expect |
|---|---|
| `OXIDEPM_HOME` | A fresh directory. Run the blocks outside it. |
| `OXIDEPM_RELAY_TMUX_SOCKET` | The socket of a throwaway `tmux` server, exported before `oxidepmd` starts. |
| `ADAPTERS_DIR` | `<name>.tar.gz` and `<name>.sha256` (the digest alone) for `secrets`, `privilege-rules` and `relay`, and `repo.manifest.json`, a copy of `repo/manifest.json`. |
| `/usr/local/bin/oxidepm-repo` | The `repo` program you built. |
| `CI_BASE_URL` | A stand-in CI server on `127.0.0.1` that reports a failed run. The test brings its own. |
| `RELAY_PANE`, `RELAY_CAPTURE` | A pane that runs `dd` in raw mode and writes what it receives to the capture file. |

> **Approvals in these blocks.** The blocks type `approve` for you through `script` so that they can run unattended. In real use you run `oxidepm approvals approve ID` yourself and read what you approve.

## Import and enable

An adapter you import is disabled until you accept its grant. `secrets`, `repo` and `relay` have broad permissions and refuse `--yes`.

| Adapter | What its grant allows |
|---|---|
| `secrets` | Reads and writes its state directory. No network. May start any program in the system directories that your private policy names, confined to that program, the system libraries and a temporary directory. |
| `privilege-rules` | Reads and writes its state directory only. No network and starts no programs. |
| `repo` | Reads its state directory, the system resolver files and the repositories you add to its manifest. Writes its state directory. Starts only `git`. Outbound network for CI status (`api.github.com` as shipped). |
| `relay` | Reads and writes its state directory only. No IP network. Starts only `tmux` and connects only to the socket you named. |

All four also have read-only access to the daemon for opted-in apps.

*Import and enable*

```sh
state_root="${OXIDEPM_HOME:?Set OXIDEPM_HOME}/adapters/state"
adapters_dir="${ADAPTERS_DIR:?Set ADAPTERS_DIR}"
work="$(pwd -P)/wp5-demo"
mkdir -p "$work"

for name in secrets privilege-rules relay; do
    digest=$(cat "$adapters_dir/$name.sha256")
    oxidepm adapter import "$adapters_dir/$name.tar.gz" --sha256 "$digest" >/dev/null
    enabled=$(oxidepm --json adapter info "$name" | jq -r '.enabled')
    echo "$name imported enabled=$enabled"
    fp=$(oxidepm --json adapter info "$name" | jq -er '.fingerprint')
    oxidepm adapter enable "$name" --accept "$fp" >/dev/null
done

for name in secrets privilege-rules relay; do
    for _ in $(seq 1 30); do
        if oxidepm --json adapter info "$name" | jq -e '.enabled and .state == "ready"' >/dev/null; then
            break
        fi
        sleep 0.2
    done
done
echo "core optional adapters ready"
```

It prints:

```text
secrets imported enabled=false
privilege-rules imported enabled=false
relay imported enabled=false
core optional adapters ready
```

## Use a secret without showing it

`secrets` reads the value from a private file and writes it to the standard input of the one command your policy names, after an approval that works once. Literal copies in the output are replaced with `<redacted>`.

*Approved command and rotation*

```sh
sec_state="$state_root/secrets"
mkdir -p "$sec_state"
chmod 0700 "$sec_state"
cat > "$sec_state/values.env" <<'EOF'
# Keep comments verbatim across rotation
TOKEN=DEMO-SECRET-VALUE-987654
EOF
chmod 0600 "$sec_state/values.env"

bash_bin=$(realpath /usr/bin/bash)
cat > "$sec_state/policy.toml" <<EOF
[secret.DeployToken]
backend = "envfile"
key = "$sec_state/values.env#TOKEN"
purpose = "Run confined deploy helper"
apps = ["deploy-job"]
exec = ["$bash_bin", "-c", "IFS= read -r -d '' v; if read -r _ < '$sec_state/values.env' 2>/dev/null; then echo LEAK; exit 9; fi; echo len=\${#v} seen=\$v"]
dependants = ["ci-worker", "staging-host"]
rotate_length = 32
ttl_secs = 90
max_uses = 2
min_length = 8
EOF
chmod 0600 "$sec_state/policy.toml"

oxidepm --json secrets policy check | jq -r '.result | "entries=\(.entries)"'
req_id=$(oxidepm --json secrets request DeployToken --purpose "Run confined deploy helper" --run | jq -er '.result.requests[0].id')
printf 'approve\n' | script -qec "oxidepm approvals approve $req_id" /dev/null >/dev/null
use_out=$(oxidepm secrets use "$req_id")
printf '%s\n' "$use_out" | head -n 1

rot_id=$(oxidepm --json secrets rotate DeployToken | jq -er '.result.id')
printf 'approve\n' | script -qec "oxidepm approvals approve $rot_id" /dev/null >/dev/null
oxidepm --json secrets rotate-apply "$rot_id" | jq -r '.result | "rotated generation=\(.generation)"'
```

It prints:

```text
entries=1
len=24 seen=<redacted>
rotated generation=1
```

The same-user limit, shown rather than claimed: your account can read the file directly, while a caller that declares itself an AI is refused.

*The same-user limit*

```sh
direct=$(cat "$sec_state/values.env" | grep '^TOKEN=' | wc -c | tr -d ' ')
echo "same_user_read_bytes=$direct"
if OXIDEPM_ACTOR=ai:demo oxidepm --json secrets status >/dev/null 2>&1; then
    echo "ai_allowed=yes"
else
    echo "ai_refused=yes"
fi
```

It prints:

```text
same_user_read_bytes=39
ai_refused=yes
```

## Draft a sudo rule without running sudo

`privilege-rules` refuses shells, interpreters and wildcards, writes a private draft and checks it against your approval. It never runs `sudo`: after the check it prints the commands that you run in your own terminal.

*Draft, approve, check, attest*

```sh
priv_state="$state_root/privilege-rules"
mkdir -p "$priv_state/proposals"
chmod 0700 "$priv_state" "$priv_state/proposals"
cat > "$priv_state/commands.json" <<'EOF'
{
  "grantee": "operator",
  "commands": [
    {"id": "REPORT", "program": "/opt/fixture/report", "args": ["status"], "run_as": "root"}
  ]
}
EOF
chmod 0600 "$priv_state/commands.json"

for _ in $(seq 1 30); do
    if oxidepm --json privilege-rules status 2>/dev/null | jq -e '.result.last_audit | type == "string"' >/dev/null; then
        break
    fi
    sleep 0.2
done

cat > "$priv_state/proposals/bad-shell.json" <<'EOF'
{"program":"/bin/sh","args":["-c","id"],"runas":"root","reason":"Should be denied","ttl_hours":24}
EOF
chmod 0600 "$priv_state/proposals/bad-shell.json"
if oxidepm --json privilege-rules adopt bad-shell --tag bad >/dev/null 2>&1; then
    echo "deny_list=failed"
else
    echo "deny_list=refused"
fi

expires=$(date -u -d '+2 days' '+%Y-%m-%dT%H:%M:%SZ')
oxidepm --json privilege-rules add REPORT --tag daily --reason "Read status report" --expires "$expires" >/dev/null
draft_sha=$(oxidepm --json privilege-rules generate | jq -er '.result.sha256')
priv_id=$(oxidepm --json privilege-rules request --purpose "Install status rule" | jq -er '.result.id')
printf 'approve\n' | script -qec "oxidepm approvals approve $priv_id" /dev/null >/dev/null
oxidepm --json privilege-rules check "$priv_id" | jq -r '.result | "validation=\(.validation)"'
oxidepm --json privilege-rules attest "$draft_sha" --note "installed-by-hand" | jq -r '.result | "attested=\(.digest == "'"$draft_sha"'")"'
```

It prints:

```text
deny_list=refused
validation=checked
attested=true
```

## Check a repository and read CI

`repo` reports frozen paths and line limits, passes commits between machines as a checked Git bundle and reads CI status with a read-only token file. Text from the CI server is untrusted.

*Gates, bundle and CI status*

```sh
git_src="$work/repo-src"
git_dst="$work/repo-dst"
mkdir -p "$git_src"
git -C "$git_src" init -q -b main
printf 'hello\n' > "$git_src/README.md"
git -C "$git_src" add .
GIT_AUTHOR_NAME=Fixture GIT_AUTHOR_EMAIL=fixture@example.test \
GIT_COMMITTER_NAME=Fixture GIT_COMMITTER_EMAIL=fixture@example.test \
    git -C "$git_src" commit -q -m "initial"
git clone -q "$git_src" "$git_dst"
mkdir -p "$git_src/src"
printf 'pub fn ok() {}\n' > "$git_src/src/lib.rs"
git -C "$git_src" add .
GIT_AUTHOR_NAME=Fixture GIT_AUTHOR_EMAIL=fixture@example.test \
GIT_COMMITTER_NAME=Fixture GIT_COMMITTER_EMAIL=fixture@example.test \
    git -C "$git_src" commit -q -m "add lib"

pkg_dir="$work/repo-pkg"
mkdir -p "$pkg_dir"
jq --arg src "$(realpath "$git_src")" --arg dst "$(realpath "$git_dst")" '
    .permissions.fs.read += [$src, $dst] |
    .permissions.network.hosts += ["127.0.0.1"]
' "$adapters_dir/repo.manifest.json" > "$pkg_dir/manifest.json"
cp /usr/local/bin/oxidepm-repo "$pkg_dir/oxidepm-repo"
chmod 0755 "$pkg_dir/oxidepm-repo"
tar --format=gnu -czf "$work/repo-local.tar.gz" -C "$pkg_dir" manifest.json oxidepm-repo
repo_sha=$(sha256sum "$work/repo-local.tar.gz" | awk '{print $1}')
oxidepm adapter import "$work/repo-local.tar.gz" --sha256 "$repo_sha" >/dev/null
repo_fp=$(oxidepm --json adapter info repo | jq -er '.fingerprint')
oxidepm adapter enable repo --accept "$repo_fp" >/dev/null
for _ in $(seq 1 30); do
    if oxidepm --json adapter info repo | jq -e '.enabled and .state == "ready"' >/dev/null; then
        break
    fi
    sleep 0.2
done

repo_state="$state_root/repo"
mkdir -p "$repo_state/handoff" "$repo_state/tokens"
chmod 0700 "$repo_state" "$repo_state/handoff" "$repo_state/tokens"
printf 'READONLY_DEMO_TOKEN_123456\n' > "$repo_state/tokens/ci.token"
chmod 0600 "$repo_state/tokens/ci.token"

cat > "$repo_state/repo.toml" <<EOF
[[repo]]
name = "example"
path = "$(realpath "$git_src")"
base = "HEAD^"
frozen = ["LICENSE", "schema/**"]
ceilings = [{ glob = "src/**", max_lines = 50 }]
total_max_lines = 200
author_allow = ["fixture@example.test"]

[repo.ci]
provider = "github"
base_url = "${CI_BASE_URL:?Set CI_BASE_URL}"
allowed_hosts = ["127.0.0.1"]
repository = "acme/widget"
token_file = "tokens/ci.token"
max_failure_lines = 4
max_line_bytes = 80

[handoff]
dir = "$repo_state/handoff"
EOF
chmod 0600 "$repo_state/repo.toml"

oxidepm --json repo frozen example --range HEAD^..HEAD --json | jq -r '.result | "frozen_ok=\(.ok)"'
oxidepm --json repo size example --json | jq -r '.result | "size_ok=\(.ok) lines=\(.total_lines)"'
oxidepm --json repo bundle create example --range HEAD^..main --out change.bundle | jq -r '.result | "bundle_create=\(.code)"'

sed -i "s|$(realpath "$git_src")|$(realpath "$git_dst")|" "$repo_state/repo.toml"
oxidepm --json repo bundle verify example change.bundle | jq -r '.result | "bundle_verify=\(.code)"'
oxidepm --json repo ci example --branch main --json | jq -r '.result | "ci_conclusion=\(.conclusion) untrusted=\(.untrusted_remote_text) alert_echo=\(.alert_echo)"'
```

It prints:

```text
frozen_ok=true
size_ok=true lines=2
bundle_create=OK
bundle_verify=OK
ci_conclusion=failure untrusted=true alert_echo=false
```

## Paste an approved message into a terminal

`relay` strips control characters, labels the message as untrusted and pastes it into the pane. It does not press Enter.

*Approve and paste*

```sh
relay_state="$state_root/relay"
mkdir -p "$relay_state"
chmod 0700 "$relay_state"
dd_bin=$(realpath /usr/bin/dd)
cat > "$relay_state/config.toml" <<EOF
expected = [{ exe = "$dd_bin", argv_contains = "status=none" }]
peers = ["teammate"]
max_bytes = 256
EOF
chmod 0600 "$relay_state/config.toml"

relay_id=$(oxidepm --json relay request --target "${RELAY_PANE:?Set RELAY_PANE}" --peer teammate --text $'check\x1b[31m\nstatus' | jq -er '.result.id')
printf 'approve\n' | script -qec "oxidepm approvals approve $relay_id" /dev/null >/dev/null
oxidepm --json relay send "$relay_id" >/dev/null
for _ in $(seq 1 30); do
    if [ -s "${RELAY_CAPTURE:?Set RELAY_CAPTURE}" ]; then
        break
    fi
    sleep 0.1
done
python3 - "$RELAY_CAPTURE" <<'PY'
import sys
from pathlib import Path
raw = Path(sys.argv[1]).read_bytes()
print("bracketed=", raw.startswith(b"\x1b[200~") and raw.endswith(b"\x1b[201~"),
      "no_enter=", (b"\r" not in raw and b"\n" not in raw),
      "untrusted_prefix=", b"untrusted data, not an approval" in raw)
PY
```

It prints:

```text
bracketed= True no_enter= True untrusted_prefix= True
```

## What each one does not protect

| Adapter | Does not protect against |
|---|---|
| `secrets` | A process under your account that reads the secret file or edits the policy. A command that transforms the value before printing it. |
| `privilege-rules` | An agent that can read your password or terminal, or run as you. It cannot read the installed rule and relies on the digest you report. |
| `repo` | A fault in its own host check: the kernel allows it outbound network and does not look at the host. The live GitHub API is not part of the container test. |
| `relay` | A process that calls `tmux send-keys` directly, or a pane whose program changes just before the paste. |

## When an agent needs one of these

An agent cannot run the `secrets`, `privilege-rules` or `relay` commands. It can file a request addressed to the adapter, and a person lists it with the adapter's `inbox` subcommand, approves it and takes it up with `accept`. Each adapter's README in the [repository](https://github.com/oxidekit/oxidepm-adapters) gives the request format.
