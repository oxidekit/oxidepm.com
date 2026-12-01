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
    top) ready; printf '$ oxidepm top\n'; timeout -s INT 4 oxidepm top || [ "$?" -eq 124 ] ;;
    *) printf 'Unknown session %s\n' "$session" >&2; exit 2 ;;
esac
