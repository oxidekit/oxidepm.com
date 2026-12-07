#!/bin/sh
# Run inside the capture container. All commands target the temporary demo daemon.
set -eu

if [ "$1" = setup ]; then
    uid=$2 gid=$3
    shift 3
    install -d -m 0700 -o "$uid" -g "$gid" /demo
    for binary in oxidepm oxidepmd oxidepm-sandbox; do
        install -m 0755 "/input-$binary" "/usr/local/bin/$binary"
    done
    if [ -d /input-adapters ]; then
        install -d -m 0755 /usr/local/share/oxidepm/adapters
        cp /input-adapters/* /usr/local/share/oxidepm/adapters/
        chmod 0644 /usr/local/share/oxidepm/adapters/*
    fi
    exec setpriv --reuid "$uid" --regid "$gid" --clear-groups sh "$0" "$@"
fi

umask 077
export LANG=C.UTF-8 TZ=UTC TERM=xterm-256color TOKIO_WORKER_THREADS=2
export HOME=/demo OXIDEPM_HOME=/demo/oxidepm
unset OXIDEPM_SOCKET OXIDEPM_ACTOR NO_COLOR COLORTERM

session=$1
show_pause=0.8
if [ "$session" = hero ]; then show_pause=4; fi
stty cols "$2" rows "$3"
mkdir -p /demo/project "$OXIDEPM_HOME"
cd /demo/project
cp /capture/fixtures/oxidepm.config.toml /capture/fixtures/Procfile.dev .

cleanup() {
    result=$?
    trap - 0
    if [ "$result" -ne 0 ] && [ -f /demo/daemon.stderr ]; then
        tail -n 12 /demo/daemon.stderr >&2
    fi
    if [ -n "${daemon_pid:-}" ]; then
        oxidepm kill >/dev/null 2>&1 || kill "$daemon_pid" 2>/dev/null || true
        wait "$daemon_pid" || true
    fi
    exit "$result"
}
trap cleanup 0
trap 'exit 130' INT
trap 'exit 143' TERM

prompt() {
    printf '$'
    printf ' %s' "$@"
    printf '\n'
}

show() {
    prompt "$@"
    "$@" || return $?
    printf '\n'
    sleep "$show_pause"
}

observe() {
    python3 /capture/observe.py "$@"
}

daemon() {
    oxidepmd >/demo/daemon.stderr 2>&1 &
    daemon_pid=$!
    attempt=0
    until [ -S "$OXIDEPM_HOME/daemon.sock" ] && oxidepm ping >/dev/null 2>&1; do
        kill -0 "$daemon_pid"
        attempt=$((attempt + 1))
        if [ "$attempt" -ge 100 ]; then
            printf 'Daemon did not become ready\n' >&2
            return 1
        fi
        sleep 0.1
    done
}

ready() {
    oxidepm start oxidepm.config.toml >/dev/null
    observe status web running 0
    observe status worker running 0
    observe status digest running 0
}

install_start() {
    show oxidepm --version
    show oxidepmd --version
    show oxidepmd --check
    show oxidepm start oxidepm.config.toml
    observe status web running 0
    observe status worker running 0 online
    observe status digest running 0
    observe web >/dev/null
    show curl -s http://127.0.0.1:8080/
}

status_table() {
    # Keep the columns aligned on builds that include ANSI escapes in table widths.
    NO_COLOR=1 show oxidepm status
}

status() {
    status_table
    show oxidepm status --json
}

crash_restart() {
    prompt touch worker.job
    touch worker.job
    observe status worker backoff 1 backoff
    status_table
    observe status worker running 1 recovered
    observe worker-log
    status_table
    show oxidepm logs worker --lines 8
}

import_procfile() {
    show cat Procfile.dev
    show oxidepm import procfile Procfile.dev --project demo --stdout
}

hold_release() {
    show oxidepm hold worker --reason maintenance
    observe hold maintenance >/dev/null
    status_table
    show oxidepm release worker
    observe hold >/dev/null
    status_table
}

agent_denied() {
    agent_socket="$OXIDEPM_HOME/agent.sock"
    [ -S "$agent_socket" ]
    show env OXIDEPM_SOCKET="$agent_socket" OXIDEPM_ACTOR=ai:demo-agent oxidepm logs web --lines 3
    if show env OXIDEPM_SOCKET="$agent_socket" OXIDEPM_ACTOR=ai:demo-agent oxidepm stop web; then
        printf 'The policy unexpectedly allowed the stop\n' >&2
        return 1
    fi
    printf '\n'
    sleep "$show_pause"
    observe status web running 0
    observe denial
    show oxidepm audit --security --actor ai:demo-agent --op stop
}

reap_list() {
    cp /capture/fixtures/reap.toml .
    show oxidepm start reap.toml
    observe status batch errored 0
    observe survivors
    show oxidepm reap --list batch
}

dashboard() {
    ready
    observe web >/dev/null
    digest=$(sha256sum /demo-bundle.tar.gz)
    oxidepm adapter import /demo-bundle.tar.gz --sha256 "${digest%% *}" --allow-reserved-name
    oxidepm adapter enable ui-tui --accept "$(observe fingerprint)"
    printf '$ oxidepm monit\n'
    # Docker's setup terminal is owned by root. Allocate the operator's own PTY so
    # the daemon can reopen its descriptors when it relays the dashboard session.
    script -q -f -e -c 'oxidepm monit' /dev/null
}

record_versions() {
    {
        printf 'version=%s\n' "$(oxidepm --version)"
        printf 'daemon_version=%s\n' "$(oxidepmd --version)"
        printf 'arch=%s\n' "$(uname -m)"
    } >"/recordings/$session.meta"
}

# A request the fixture agent files on its own socket. Prints the approval id.
agent_request() {
    OXIDEPM_SOCKET="$OXIDEPM_HOME/agent.sock" OXIDEPM_ACTOR=ai:demo-agent \
        python3 /capture/fixtures/agent_request.py
}

# The screen sessions do their setup silently and print only the commands they show.
screen_status_table() {
    ready >/dev/null
    touch worker.job
    observe status worker running 1
    show oxidepm status
}

screen_status_backoff() {
    ready >/dev/null
    touch worker.job
    observe status worker backoff 1
    show oxidepm status
}

screen_crash_log() {
    ready >/dev/null
    touch worker.job
    observe status worker running 1
    observe worker-log
    show oxidepm logs worker --lines 6
}

screen_denied_protected() {
    ready >/dev/null
    observe web >/dev/null
    agent_socket="$OXIDEPM_HOME/agent.sock"
    [ -S "$agent_socket" ]
    OXIDEPM_SOCKET="$agent_socket" OXIDEPM_ACTOR=ai:demo-agent oxidepm logs web --lines 3 >/dev/null
    if show env OXIDEPM_SOCKET="$agent_socket" OXIDEPM_ACTOR=ai:demo-agent oxidepm stop web; then
        printf 'The policy unexpectedly allowed the stop\n' >&2
        return 1
    fi
    printf '\n'
    sleep "$show_pause"
    observe status web running 0
    observe denial
    show oxidepm audit --security --actor ai:demo-agent --op stop
}

screen_approval_pending() {
    ready >/dev/null
    id=$(agent_request)
    show oxidepm approvals show "$id"
}

screen_approval_decided() {
    ready >/dev/null
    id=$(agent_request)
    prompt oxidepm approvals approve "$id"
    # The daemon wants a terminal on the operator's side, so the word is typed at a real
    # PTY, a moment after the prompt has been drawn.
    (sleep 1.5; printf 'approve\n') | script -q -f -e -c "oxidepm approvals approve $id" /dev/null
    printf '\n'
    sleep "$show_pause"
    show oxidepm approvals show "$id"
}

screen_hold_status() {
    ready >/dev/null
    show oxidepm hold worker --reason maintenance
    observe hold maintenance >/dev/null
    show oxidepm status
}

cap_human() {
    out=$1
    shift
    {
        prompt "$@"
        "$@" 2>&1
    } >>"$out"
}

cap_human_fail() {
    out=$1
    shift
    {
        prompt "$@"
        if "$@" 2>&1; then
            printf 'Command unexpectedly succeeded: %s\n' "$*" >&2
            return 1
        fi
    } >>"$out"
}

cap_agent() {
    out=$1
    shift
    {
        printf 'agent$'
        printf ' %s' "$@"
        printf '\n'
        OXIDEPM_SOCKET="$OXIDEPM_HOME/agent.sock" OXIDEPM_ACTOR=ai:assistant "$@" 2>&1
    } >>"$out"
}

cap_agent_fail() {
    out=$1
    shift
    {
        printf 'agent$'
        printf ' %s' "$@"
        printf '\n'
        if OXIDEPM_SOCKET="$OXIDEPM_HOME/agent.sock" OXIDEPM_ACTOR=ai:assistant "$@" 2>&1; then
            printf 'Agent command unexpectedly succeeded: %s\n' "$*" >&2
            return 1
        fi
    } >>"$out"
}

docs_captures() {
    export NO_COLOR=1
    cap_dir=/recordings/captures
    mkdir -p "$cap_dir"
    cp /capture/fixtures/docs.config.toml /capture/fixtures/crash.toml \
        /capture/fixtures/bad.toml /capture/fixtures/api-only.toml \
        /capture/fixtures/cycle.toml /capture/fixtures/hero-worker.toml .
    : >/demo/app.js

    # Phase A: empty daemon (no apps, no adapters)
    cap_human "$cap_dir/status-daemon.txt" oxidepm status --daemon
    cap_human "$cap_dir/adapter-list.txt" oxidepm adapter list
    cap_human_fail "$cap_dir/notify-missing.txt" oxidepm notify status
    cap_human_fail "$cap_dir/runtime-missing.txt" oxidepm start /demo/app.js
    cap_human_fail "$cap_dir/show-missing.txt" oxidepm show /missing-page
    cap_human_fail "$cap_dir/config-bad-key.txt" oxidepm start bad.toml

    # Phase B: bundled adapters (watch, notifier)
    cap_human "$cap_dir/adapter-import.txt" oxidepm adapter import --bundled watch
    {
        prompt oxidepm adapter enable watch
        python3 /capture/fixtures/pty_run.py "Enable watch with this grant? [y/N]" "$(printf 'n\n')" \
            oxidepm adapter enable watch
    } >"$cap_dir/adapter-enable.txt"
    oxidepm adapter enable watch --accept "$(observe fingerprint watch)" >/dev/null
    cap_human "$cap_dir/adapter-info.txt" oxidepm adapter info watch
    cap_human "$cap_dir/adapter-update.txt" oxidepm adapter update --all
    oxidepm adapter import --bundled notifier >/dev/null
    oxidepm adapter enable notifier --accept "$(observe fingerprint notifier)" >/dev/null
    cap_human "$cap_dir/adapter-list-installed.txt" oxidepm adapter list
    cap_human "$cap_dir/notify-status.txt" oxidepm notify status
    oxidepm adapter disable watch >/dev/null
    oxidepm adapter disable notifier >/dev/null

    # Phase C: docs-stack lifecycle, starting/waiting, status, env, restart, dry runs
    cap_human "$cap_dir/start-config.txt" oxidepm start docs.config.toml
    observe status db running 0
    observe status api starting 0
    observe status web waiting 0
    cap_human "$cap_dir/status-starting.txt" oxidepm status
    observe status api running 0
    observe status web running 0
    cap_human "$cap_dir/status-docs.txt" oxidepm status
    cap_human "$cap_dir/status-more.txt" oxidepm status --more
    cap_human "$cap_dir/status-json.txt" oxidepm --json status
    cap_human "$cap_dir/env-list.txt" oxidepm env list api
    cap_human "$cap_dir/restart-web.txt" oxidepm restart web
    observe status web running any
    cap_human "$cap_dir/restart-dry.txt" oxidepm restart db --dry-run
    cap_human "$cap_dir/stop-all-dry.txt" oxidepm stop all --dry-run

    # Phase D: agent socket requests, audit log, and policy set
    [ -S "$OXIDEPM_HOME/agent.sock" ]
    cap_agent "$cap_dir/agent-denied.txt" oxidepm stop web --dry-run
    printf '\n' >>"$cap_dir/agent-denied.txt"
    cap_agent_fail "$cap_dir/agent-denied.txt" oxidepm restart db
    printf '\n' >>"$cap_dir/agent-denied.txt"
    cap_agent_fail "$cap_dir/agent-denied.txt" oxidepm delete api
    cap_agent_fail "$cap_dir/agent-all.txt" oxidepm stop all
    tail -n 3 "$OXIDEPM_HOME/audit/audit-security.jsonl" >"$cap_dir/audit-json.txt"
    cap_human "$cap_dir/policy-set.txt" oxidepm policy set web --protected
    cap_human "$cap_dir/audit.txt" oxidepm audit --tail 7
    cap_human "$cap_dir/policy-set-dry.txt" oxidepm policy set web --protected=false --dry-run

    # Phase E: hero-stack and exporter-prometheus metrics
    oxidepm start hero-worker.toml >/dev/null
    observe status worker running 0
    touch worker.job
    observe status worker running 1
    cap_human "$cap_dir/status-hero.txt" oxidepm status
    oxidepm adapter import --bundled exporter-prometheus >/dev/null
    oxidepm adapter enable exporter-prometheus --accept "$(observe fingerprint exporter-prometheus)" >/dev/null
    observe metrics
    cap_human "$cap_dir/exporter-metrics.txt" curl -s 127.0.0.1:9616/metrics
    oxidepm adapter disable exporter-prometheus >/dev/null

    # Phase F: refused dependency starts
    oxidepm delete api >/dev/null
    oxidepm delete web >/dev/null
    oxidepm delete worker >/dev/null
    oxidepm stop db >/dev/null
    observe status db stopped any
    cap_human_fail "$cap_dir/deps-refused.txt" oxidepm start api-only.toml
    printf '\n' >>"$cap_dir/deps-refused.txt"
    cap_human_fail "$cap_dir/deps-refused.txt" oxidepm start cycle.toml

    # Phase G: crash loop
    oxidepm delete all >/dev/null
    cap_human "$cap_dir/start-crash.txt" oxidepm start crash.toml
    observe status mailer errored 3
    observe mailer-log
    cap_human "$cap_dir/crash-loop.txt" oxidepm status
    cap_human "$cap_dir/crash-loop.txt" oxidepm logs mailer --lines 3
}

daemon
record_versions
case "$session" in
    install-start) install_start ;;
    status) ready; status ;;
    crash-restart) ready; crash_restart ;;
    import-procfile) import_procfile ;;
    hold-release) ready; hold_release ;;
    agent-denied) ready; observe web >/dev/null; agent_denied ;;
    reap-list) reap_list ;;
    hero)
        install_start
        status_table
        crash_restart
        agent_denied
        observe trace
        ;;
    tui | tui-narrow | screen-tui-processes | screen-tui-narrow) dashboard ;;
    screen-status-table) screen_status_table ;;
    screen-status-backoff) screen_status_backoff ;;
    screen-crash-log) screen_crash_log ;;
    screen-denied-protected) screen_denied_protected ;;
    screen-approval-pending) screen_approval_pending ;;
    screen-approval-decided) screen_approval_decided ;;
    screen-hold-status) screen_hold_status ;;
    docs-captures) docs_captures ;;
    top) ready; printf '$ oxidepm top\n'; timeout -s INT 4 oxidepm top || [ "$?" -eq 124 ] ;;
    *) printf 'Unknown session %s\n' "$session" >&2; exit 2 ;;
esac
