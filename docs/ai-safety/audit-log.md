# Audit log

What the daemon records, when writes are required, and how to read the audit log.

Source: https://oxidepm.com/docs/ai-safety/audit-log/

The audit log covers requests by non-human actors, caution and dangerous requests by humans, and denials. Some repeated requests are aggregated and a write can fail.

## The files

The log is two JSON-lines files in `~/.oxidepm/audit/` (the directory is mode 0700, the files 0600, created when the first line is written):

- `audit.jsonl`: every recorded request.
- `audit-security.jsonl`: a separate rotation for denials, dangerous requests and changes by non-human actors. Routine reads are excluded.

An individually recorded request has a `decision` line (who asked, the operation and its tier, the selector and the apps it reached, `allow` or `deny` with the reason) and, if it ran, a `result` line (`ok`, the error code, how many apps changed or failed, the milliseconds). The two share a `req` number the daemon assigns. The id the client chose is kept as `client_req`. A start also records the program, the number of arguments and a digest of them. `seq` counts up across rotation, so a gap shows a lost line.

*Lines of audit-security.jsonl*

```text
{"v":1,"seq":27,"prev":"2720ccd96536a2015efbf1556de41b0a","ts":"2026-12-07T02:09:39.084Z","phase":"decision","req":"r79","client_req":"123-1","actor":{"class":"ai","label":"assistant","via":"agent","pid":291,"uid":1001},"op":"restart","tier":"caution","selector":"db","decision":"deny","deny":{"code":"E_PROTECTED","why":"ai:assistant may not restart protected app(s): db. A protected app is read-only for anything but a person"},"dry_run":false}
{"v":1,"seq":28,"prev":"ebbc52b607c930a671565d9688a63ad0","ts":"2026-12-07T02:09:39.085Z","phase":"decision","req":"r80","client_req":"126-1","actor":{"class":"ai","label":"assistant","via":"agent","pid":294,"uid":1001},"op":"delete","tier":"dangerous","selector":"api","decision":"deny","deny":{"code":"E_POLICY_DENIED","why":"ai:assistant may not make the request 'delete': it is a dangerous request. Ask a person to run it"},"dry_run":false}
{"v":1,"seq":29,"prev":"a7de8fbcb73fbd0b04caeebb0867f758","ts":"2026-12-07T02:09:39.086Z","phase":"decision","req":"r81","client_req":"129-1","actor":{"class":"ai","label":"assistant","via":"agent","pid":297,"uid":1001},"op":"stop","tier":"caution","selector":"all","decision":"deny","deny":{"code":"E_POLICY_DENIED","why":"ai:assistant may not use 'all' or a tag with 'stop': name the apps"},"dry_run":false}
```

## What is recorded

- Requests of non-human actors. Repeated `ping`, `hello` and `status` are one line per actor and operation per minute, with a count. `show`, `describe` and `logs` are one line each, with the app, because they are how arguments and logs are read.
- A person's caution and dangerous requests.
- Denials. Over-limit refusals are counted by actor and minute.

## What is never written

Request records omit environment values, hook and probe scripts, raw arguments, application log lines, the app spec and adapter configuration. Free-text fields such as notes and reasons are bounded. Keep secrets out of those fields.

## Written before it runs

A non-human actor's caution or dangerous request is written to disk before it runs. If the log cannot be written (the directory is a file, the disk is full, the writer is stuck), the request is refused with `E_AUDIT_UNAVAILABLE` and nothing happens. Reads and ordinary human stops can continue while audit is degraded, and lost lines are counted. [Approval decisions and claims](https://github.com/oxidekit/oxidepm/blob/v0.5.0/docs/APPROVALS.md) require an acknowledged audit write before the daemon changes state. `oxidepm status --daemon` shows `audit log: ok` or `degraded`, how many lines were lost, and what is wrong.

## Read it

*Terminal output of oxidepm audit*

```text
$ oxidepm audit --tail 7
2026-12-07T02:09:39.079Z #33     ai:assistant stop [caution] allow web (dry run)
2026-12-07T02:09:39.083Z #34     result r78 ok changed=0 failed=0 0ms
2026-12-07T02:09:39.084Z #35     ai:assistant restart [caution] DENIED E_PROTECTED: ai:assistant may not restart protected app(s): db. A protected app is read-only for anything but a person db
2026-12-07T02:09:39.085Z #36     ai:assistant delete [dangerous] DENIED E_POLICY_DENIED: ai:assistant may not make the request 'delete': it is a dangerous request. Ask a person to run it api
2026-12-07T02:09:39.086Z #37     ai:assistant stop [caution] DENIED E_POLICY_DENIED: ai:assistant may not use 'all' or a tag with 'stop': name the apps all
2026-12-07T02:09:39.088Z #38     human:cli set_policy [dangerous] allow web
2026-12-07T02:09:39.089Z #39     result r82 ok changed=1 failed=0 0ms
```

```sh
oxidepm audit --tail 50
oxidepm audit --actor ai:assistant        # or just `ai`, or just `assistant`
oxidepm audit --op restart
oxidepm audit --since 30m              # or an RFC 3339 time
oxidepm audit --security               # the second file
oxidepm --json audit                   # one JSON object per line
```

`oxidepm audit` reads the files directly, so it works with the daemon down. A request that matches keeps its result line. The audit command replaces control characters when it displays actor-supplied text such as labels and reasons.

## Rotation and limits

The files rotate at 10 MiB (5 MiB for the security file) and keep ten each. File permissions restrict access. A process running as the daemon user can rewrite the files and the database.
