# The host API

How an adapter asks the daemon to do something, and what the grant allows.

Source: https://oxidepm.com/docs/adapter-protocol/host-api/

An adapter reaches the daemon through `host.request` and nothing else. `params.request` is the object the CLI would send, for example `{"type":"stop","selector":{"by":"name","value":"web"}}`. `params.dry_run` asks for a plan instead of the action. A request that only reads ignores it. `params.end_user` is an optional label of at most 64 characters, with control characters removed, for the adapter's own end user. The answer's `result.response` is the daemon's response, exactly as the CLI would get it.

*host.request and its reply*

```text
adapter: {"jsonrpc":"2.0","id":1,"method":"host.request","params":{"request":{"type":"stop","selector":{"by":"name","value":"web"}},"dry_run":true}}
daemon:  {"jsonrpc":"2.0","id":1,"result":{"response":{"type":"error","code":"E_POLICY_DENIED","message":"denied"}}}
```

## The daemon decides who is asking

- The request is handled as the adapter, named by the connection, under the grant the user accepted when the adapter was enabled. Nothing the adapter writes can change that. An `actor`, `reveal`, `dry_run` or any other field inside the request object, or extra fields in `params`, is not read. Only `request`, `dry_run` and `end_user` are taken from `params`.
- The request goes through the same policy, audit log and dry-run handling as a request from the CLI. A refusal is a normal response (`type: "error"`, with `E_POLICY_DENIED`, `E_PROTECTED`, `E_RATE_LIMITED`, `E_SHUTTING_DOWN` and so on), not a protocol error. Denied requests are written to the audit log with the adapter's name.
- The `end_user` label is written to the audit log as an unverified label. It is never used in a decision.

## What a grant allows

- `read`: safe requests (`status`, `status_snapshot`, `show`, `describe`, `logs`, `daemon_status`, `reap --list`, `audit.tail`, `audit.verify`, `approvals list`/`show`, `adapter list`/`info`), plus approval requests (`approval.request`, `approval.cancel`, `approval.consume`).
- `lifecycle`: also stops, restarts, reloads, scales and reaps apps (`stop`, `restart`, `reload`, `scale`, `reap`).
- `admin`: also starts apps and does the dangerous and global requests (`start`, `delete`, `flush`, plus `save` and `resurrect` when scope is `all`).
- `host.admission`: separate boolean grant required to set and clear app launch holds (`set_hold`, `clear_hold`).

Changes require an unprotected app. With an `opted-in` grant, changes also require the app to list the adapter under `adapters`. The host level can allow reads of protected apps and apps without that opt-in. `kill`, `set_policy`, `approval.decide`, revealing environment values (`show`/`describe --reveal`) and adapter lifecycle writes (`install`, `enable`, `disable`, `remove`, `rollback`, `index.update`) are human-only, whatever the grant.

For `provider.secret`, the daemon calls the adapter rather than the other way around: an adapter declaring `provider.secret` in `provides.serves` answers daemon-initiated secret lookups (sending `provider.secret` from an adapter is refused with `-32601`). See [Secret provider](https://oxidepm.com/docs/adapter-protocol/messages/#secret-provider).

## Reading the audit log

> **New in 0.6.0.** `audit.tail` and `audit.verify` are not in 0.5.0. A daemon that has them lists `audit-read` among its features.

A `read` grant also allows two requests, so that an adapter needs no file access to look at the [audit log](https://oxidepm.com/docs/ai-safety/audit-log/):

- `{"type":"audit.tail"}` returns recent records, newest first. It takes the optional fields `limit`, `app`, `actor`, `op`, `since` and `security`. The answer holds at most 500 records and 192 KiB, and sets `truncated` when either bound removed records.
- `{"type":"audit.verify"}` checks the hash chain of the retained files. It takes the optional fields `security` and `expect_head`.

People and AI actors may make the same two requests. The records hold no environment values, scripts, arguments or log lines, but treat the text that an actor wrote (labels, notes, reasons) as untrusted.

## Logs and size

`logs` returned to adapters and AI actors use a maximum of 10 000 lines and 1 MiB, keeping the newest lines. The daemon filters exact matches of known app environment values, including qualifying value lines of at least six UTF-8 bytes. Output may still contain secrets the filter cannot match. An answer that would not fit in a frame returns `E_REQUEST_TOO_LARGE`.

## Rates

32 requests in flight (the grant may ask for up to 128; the next one is answered with `E_ADAPTER_BUSY`, `-32029`). 50 requests a second with a burst of 100, and 5 requests that change something a minute with a burst of 10 (`E_RATE_LIMITED`). An adapter answered with `E_RATE_LIMITED` 20 times within 10 seconds commits a violation. A `params` that is not a request answers error `-32602`, and that is not a violation.

## Audit notes

`host.audit_note` takes `{"text": "..."}` and writes a line to the audit log, tagged with the adapter's name and cut at 256 characters. It counts against the same rate, and a note is dropped, not waited for, when the log's queue is full.

*host.audit_note*

```text
adapter: {"jsonrpc":"2.0","id":2,"method":"host.audit_note","params":{"text":"sent a message"}}
```
