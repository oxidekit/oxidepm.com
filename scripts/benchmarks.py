"""Generated benchmark tables, charts and checks from raw JSON results.

Every measured number on /benchmarks/ comes from the unmodified JSON files in
src/benchmarks/ through {{bench:...}} tokens resolved at build time.

Standard library only.
"""

import hashlib
import html
import json
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

TOKEN = re.compile(r"\{\{bench:([a-z0-9-]+)\}\}")
DIGIT_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])\d+(?:[.,]\d+)?\s*(?:KiB|MiB|GiB|kB|MB|GB|ms|µs|us|s|h|%|x)(?![A-Za-z0-9_])"
)
BANNED_CLAIMS_RE = re.compile(
    r"\b(?:fastest|zero|secure|unhackable|production[- ]ready|guarantees?)\b", re.I
)
UNMEASURED_COMP_RE = re.compile(r"\b(?:faster\s+than|lighter\s+than)\b", re.I)
PRIVATE_ID_RE = re.compile(
    r"(?:/home/|/mnt/|/root/|/tmp/|/Users/|\"hostname\"\s*:|"
    r"\b(?:10|192\.168|172\.(?:1[6-9]|2[0-9]|3[01]))\.[0-9]+\.[0-9]+\.[0-9]+\b)",
    re.I,
)
REPO = "https://github.com/oxidekit/oxidepm"
COMPARATORS = (
    ("PM2", "Not measured on this host"),
    ("systemd", "Not measured on this host"),
    ("Supervisor", "Not measured on this host"),
    ("Oxmgr", "Not measured on this host"),
)


def esc(value):
    return html.escape(str(value), quote=True)


def corners():
    return '<i class="corner tl"></i><i class="corner tr"></i><i class="corner bl"></i><i class="corner br"></i>'


def bench_dir(root):
    return Path(root) / "src" / "benchmarks"


def load_dataset(root):
    base = bench_dir(root)
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    return {
        "manifest": manifest,
        "standard_manifest": json.loads((base / "standard" / "manifest.json").read_text(encoding="utf-8")),
        "standard_summary": json.loads((base / "standard" / "summary.json").read_text(encoding="utf-8")),
        "crash_manifest": json.loads((base / "crash-recovery" / "manifest.json").read_text(encoding="utf-8")),
        "crash_summary": json.loads((base / "crash-recovery" / "summary.json").read_text(encoding="utf-8")),
        "soak_manifest": json.loads((base / "soak" / "manifest.json").read_text(encoding="utf-8")),
        "soak_summary": json.loads((base / "soak" / "summary.json").read_text(encoding="utf-8")),
        "soak_trend": json.loads((base / "soak" / "trend.json").read_text(encoding="utf-8")),
    }


def sources(root):
    base = bench_dir(root)
    files = [Path(__file__), base / "manifest.json"]
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest.get("files", []):
        files.append(base / entry["path"])
    return files


def copy_assets(root, out):
    src = bench_dir(root)
    dst = Path(out) / "assets" / "benchmarks"
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / "manifest.json", dst / "manifest.json")
    manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest.get("files", []):
        rel = Path(entry["path"])
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)


def _fmt_ms(seconds, decimals=1):
    if seconds is None:
        return "–"
    return f"{seconds * 1000.0:.{decimals}f}"


def _fmt_mib(kib):
    return f"{kib / 1024.0:.2f}"


def _fmt_int(n):
    return f"{int(n):,}"


def _parse_kb(text):
    match = re.search(r"(\d+)", str(text))
    return int(match.group(1)) if match else 0


def _table_wrap(block_id, headers, rows):
    th = "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
    tr_html = []
    for row in rows:
        cells = []
        for idx, cell in enumerate(row):
            if isinstance(cell, tuple) and cell[0] == "raw":
                cells.append(f"<td>{cell[1]}</td>")
            elif idx == 0:
                cells.append(f"<td>{esc(cell)}</td>")
            else:
                cells.append(f'<td class="num-cell">{esc(cell)}</td>')
        tr_html.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f'<div class="table-wrap bench-table" data-bench="{esc(block_id)}">'
        f"<table><thead><tr>{th}</tr></thead><tbody>{''.join(tr_html)}</tbody></table></div>"
    )


def _bar_svg(block_id, title, desc, items, unit, max_value=None):
    """Render an inline horizontal bar chart using site CSS tokens only."""
    width = 640
    label_x = 12
    bar_x = 228
    bar_max_w = 290
    val_x = bar_x + bar_max_w + 12
    row_h = 34
    top_pad = 16
    bottom_pad = 14
    height = top_pad + len(items) * row_h + bottom_pad
    peak = max_value if max_value is not None else max((val for _, val, _ in items), default=1.0)
    if peak <= 0:
        peak = 1.0

    tid = f"bench-{block_id}-title"
    did = f"bench-{block_id}-desc"
    parts = [
        f'<figure class="blueprint bench-chart" data-bench="{esc(block_id)}">{corners()}',
        f'<svg xmlns="http://www.w3.org/2000/svg" role="img" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" aria-labelledby="{tid} {did}">',
        f'<title id="{tid}">{esc(title)}</title>',
        f'<desc id="{did}">{esc(desc)}</desc>',
    ]
    for idx, (label, value, text_val) in enumerate(items):
        y = top_pad + idx * row_h
        bar_y = y + 5
        bar_h = 18
        bar_w = max(2, round((value / peak) * bar_max_w))
        parts.append(
            f'<text x="{label_x}" y="{y + 18}" fill="var(--color-text)" '
            f'font-size="13" font-family="var(--font-body)">{esc(label)}</text>'
        )
        parts.append(
            f'<rect x="{bar_x}" y="{bar_y}" width="{bar_max_w}" height="{bar_h}" '
            f'fill="var(--color-surface)" stroke="var(--color-divider)" stroke-width="1"/>'
        )
        parts.append(
            f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" '
            f'fill="var(--color-accent-solid)"/>'
        )
        parts.append(
            f'<text x="{val_x}" y="{y + 18}" fill="var(--ink-2)" '
            f'font-size="13" font-family="var(--font-mono)">{esc(text_val)} {esc(unit)}</text>'
        )
    parts.append("</svg>")
    parts.append(f'<figcaption class="bench-cap">{esc(title)}. {esc(desc)}</figcaption>')
    parts.append("</figure>")
    return "".join(parts)


def render_block(name, data):
    sm = data["standard_manifest"]
    ss = data["standard_summary"]
    cm = data["crash_manifest"]
    cs = data["crash_summary"]
    km = data["soak_manifest"]
    ks = data["soak_summary"]
    kt = data["soak_trend"]
    mf = data["manifest"]

    if name == "headline":
        idle10 = ss["idle"]["10"]
        start100 = ss["start"]["100"]["ready_all_s"]
        app_crash = cs["recovery"]["app_crash"]
        slope_hr = ks["rss_slope_kb_per_s"] * 3600.0
        alarms_count = len(kt["alarms"])
        alarm_note = "no trend alarms" if alarms_count == 0 else f"{alarms_count} trend alarms"
        items = [
            (
                "Idle daemon (10 apps)",
                f"{_fmt_mib(idle10['daemon_rss_kb']['median'])} MiB RSS · {idle10['daemon_cpu_percent']['median']:.3f}% CPU",
                f"median over {idle10['blocks']} blocks",
            ),
            (
                "Fleet start (100 apps)",
                f"{_fmt_ms(start100['median'])} ms ready",
                f"{start100['n_valid']} valid, {start100['n_failed']} failed",
            ),
            (
                "App crash recovery",
                f"{_fmt_ms(app_crash['median'], 2)} ms p50 · {_fmt_ms(app_crash['p95'], 2)} ms p95",
                f"{app_crash['n_valid']} kills, includes {cm['settings']['fixture_restart_policy']['restart_delay']} ms delay",
            ),
            (
                "24 h publishable soak",
                f"{_fmt_int(ks['samples'])} samples · {slope_hr:.2f} KiB/h slope",
                f"{ks['missing_status_samples']} failed probes, {alarm_note}",
            ),
        ]
        lis = "".join(
            f"<li><b>{esc(k)}</b><strong>{esc(v)}</strong><span>{esc(s)}</span></li>"
            for k, v, s in items
        )
        return f'<ul class="bench-strip" data-bench="headline">{lis}</ul>'

    if name == "machine":
        mem_kb = _parse_kb(sm["mem_total_kb"])
        mem_gib = mem_kb / (1024.0 * 1024.0)
        gov = "unset (null in VM guest)" if sm["governor"] is None else str(sm["governor"])
        rows = [
            ("Environment", "Dedicated-vCPU Linux cloud VM (virtualized timing, not bare metal)"),
            ("CPU", f"{sm['cpu_model']}, {sm['cpu_count']} dedicated vCPUs ({sm['machine']})"),
            ("Memory", f"32 GiB VM ({_fmt_int(mem_kb)} kB / {mem_gib:.1f} GiB OS-visible; swap {sm['swap_total_kb']})"),
            ("Kernel and OS", f"Ubuntu Linux, kernel {sm['kernel']}"),
            ("CPU governor", gov),
            ("CPU pinning", f"Manager and apps on CPUs {sm['manager_cpus']}; probe on CPU {sm['probe_cpus']}"),
            (
                "Host 1-min load",
                f"crash-recovery {cm['load_1m_start']:.2f} to {cm['load_1m_end']:.2f}; "
                f"soak {km['load_1m_start']:.2f} to {km['load_1m_end']:.2f}",
            ),
            ("Harness runtime", f"Schema {sm['schema']}, Python {sm['python']}, seed {sm['settings']['seed']}"),
        ]
        dl = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in rows)
        return f'<dl class="facts bench-gen" data-bench="machine">{dl}</dl>'

    if name == "versions":
        ver = sm["oxidepm_version"]
        tag = mf["release_tag"]
        commit = mf["harness_commit"]
        rows = [
            (
                "OxidePM release",
                f'<a href="{REPO}/releases/tag/{esc(tag)}"><code>{esc(ver)}</code></a> (tag <code>{esc(tag)}</code>)',
            ),
            (
                "Harness source",
                f'<a href="{REPO}/tree/{esc(commit)}/bench"><code>bench/</code> at <code>{esc(commit[:12])}</code></a> '
                f'(<a href="{REPO}/blob/{esc(commit)}/docs/BENCHMARKS.md">docs/BENCHMARKS.md</a>)',
            ),
            ("oxidepm SHA-256", f"<code>{esc(sm['oxidepm_sha256'])}</code>"),
            ("oxidepmd SHA-256", f"<code>{esc(sm['oxidepmd_sha256'])}</code>"),
            ("Fixture SHA-256", f"<code>{esc(sm['fixture_sha256'])}</code>"),
            (
                "Run timestamps (UTC)",
                f"standard <code>{esc(sm['created_utc'])}</code> · "
                f"crash-recovery <code>{esc(cm['created_utc'])}</code> · "
                f"soak start <code>{esc(km['created_utc'])}</code>",
            ),
        ]
        dl = "".join(f'<div><dt>{esc(k)}</dt><dd class="bench-mono-wrap">{v}</dd></div>' for k, v in rows)
        return f'<dl class="facts bench-gen" data-bench="versions">{dl}</dl>'

    if name == "method":
        s_set = sm["settings"]
        c_set = cm["settings"]
        k_set = km["settings"]
        delay_ms = c_set["fixture_restart_policy"]["restart_delay"]
        soak_h = int(round(k_set["duration_seconds"] / 3600.0))
        warmup_h = int(round(k_set["trend_warmup_seconds"] / 3600.0))
        bullets = [
            (
                f"What is timed: offline Linux harness driving compiled native fixtures (bench/fixture.rs) "
                f"over Unix sockets with CLOCK_MONOTONIC; fleet start (scales {s_set['scales']}), status "
                f"(RPC and CLI), manual restart, policy-inclusive crash recovery ({delay_ms} ms first restart "
                f"delay), and idle daemon RSS/CPU."
            ),
            (
                f"Sample counts: {s_set['idle_blocks']} independent idle blocks ({int(s_set['idle_warm'])} s "
                f"warm-up plus {int(s_set['idle_seconds'])} s at 1 Hz), {s_set['trials']} fleet starts per scale, "
                f"{s_set['status_samples']} status samples per scale, {s_set['restarts']} manual restarts, and "
                f"{s_set['crashes']} crash recoveries in the standard run; plus {c_set['app_kills']} app kills "
                f"and {c_set['daemon_kills']} daemon kills in the crash-recovery run."
            ),
            (
                "Warm-up and failures: one warm-up trial per timed scenario is recorded and excluded from "
                "aggregates; all failures and timeouts remain in the denominator; p95 is reported only when "
                "at least 40 valid samples exist."
            ),
            (
                f"CPU pinning and isolation: manager and fixtures pinned to CPUs {sm['manager_cpus']}, probe "
                f"pinned to CPU {sm['probe_cpus']}, fresh private HOME and OXIDEPM_HOME per scenario, "
                f"fixed seed {s_set['seed']}, no external network."
            ),
            (
                f"Continuous {soak_h} h publishable soak: {k_set['apps']} steady fixtures plus one restarted "
                f"every {k_set['churn_seconds']} s and one killed every {k_set['crash_seconds']} s, sampled "
                f"every {k_set['sample_seconds']} s ({_fmt_int(ks['samples'])} total samples) with a "
                f"{warmup_h} h trend warm-up ({_fmt_int(ks['trend_samples'])} trend samples) and "
                f"Theil–Sen plus Mann–Kendall leak checks every {int(k_set['trend_evaluate_every_s'] / 60)} min."
            ),
        ]
        lis = "".join(f"<li>{esc(b)}</li>" for b in bullets)
        return f'<ol class="bench-method bench-gen" data-bench="method">{lis}</ol>'

    if name == "idle-table":
        headers = [
            "Managed apps",
            "Blocks",
            "Daemon RSS median (MiB)",
            "Daemon RSS range (MiB)",
            "Daemon CPU median",
            "Daemon CPU range",
            "RSS / app (KiB)",
            "CPU / app",
            "Fixture RSS total (MiB)",
        ]
        rows = []
        for scale in ("0", "1", "10", "100"):
            d = ss["idle"][scale]
            rss = d["daemon_rss_kb"]
            cpu = d["daemon_cpu_percent"]
            per_rss = "–" if "overhead_per_app_rss_kb" not in d else f"{d['overhead_per_app_rss_kb']:.1f}"
            per_cpu = "–" if "overhead_per_app_cpu_percent" not in d else f"{d['overhead_per_app_cpu_percent']:.4f}%"
            rows.append([
                scale,
                str(d["blocks"]),
                _fmt_mib(rss["median"]),
                f"{_fmt_mib(rss['min'])}–{_fmt_mib(rss['max'])}",
                f"{cpu['median']:.3f}%",
                f"{cpu['min']:.3f}%–{cpu['max']:.3f}%",
                per_rss,
                per_cpu,
                _fmt_mib(d["fixture_rss_kb_total_median"]),
            ])
        return _table_wrap("idle-table", headers, rows)

    if name == "idle-chart":
        items = []
        for scale, label in (("0", "0 apps (empty)"), ("1", "1 app"), ("10", "10 apps"), ("100", "100 apps")):
            mib = ss["idle"][scale]["daemon_rss_kb"]["median"] / 1024.0
            items.append((label, mib, f"{mib:.2f}"))
        desc = ", ".join(f"{lbl} {txt} MiB" for lbl, _, txt in items) + "."
        return _bar_svg("idle-chart", "Idle daemon resident memory (median RSS across 3 blocks)", desc, items, "MiB")

    if name == "lifecycle-table":
        headers = ["Scenario", "n (valid / failed)", "Median (ms)", "Q1–Q3 (ms)", "Min–Max (ms)", "p95 (ms)"]
        specs = [
            ("Start 1 app (ready)", ss["start"]["1"]["ready_all_s"]),
            ("Start 1 app (CLI done)", ss["start"]["1"]["cli_done_s"]),
            ("Start 10 apps (ready)", ss["start"]["10"]["ready_all_s"]),
            ("Start 10 apps (CLI done)", ss["start"]["10"]["cli_done_s"]),
            ("Start 100 apps (ready)", ss["start"]["100"]["ready_all_s"]),
            ("Start 100 apps (CLI done)", ss["start"]["100"]["cli_done_s"]),
            ("Status 1 app (RPC)", ss["status"]["1"]["rpc_s"]),
            ("Status 1 app (CLI)", ss["status"]["1"]["cli_s"]),
            ("Status 10 apps (RPC)", ss["status"]["10"]["rpc_s"]),
            ("Status 10 apps (CLI)", ss["status"]["10"]["cli_s"]),
            ("Status 100 apps (RPC)", ss["status"]["100"]["rpc_s"]),
            ("Status 100 apps (CLI)", ss["status"]["100"]["cli_s"]),
            ("Manual restart (1 app)", ss["restart"]),
            (f"Crash recovery (includes {cm['settings']['fixture_restart_policy']['restart_delay']} ms delay)", ss["crash"]),
        ]
        rows = []
        for label, m in specs:
            rows.append([
                label,
                f"{m['n_valid']} / {m['n_failed']}",
                _fmt_ms(m["median"]),
                f"{_fmt_ms(m['q1'])}–{_fmt_ms(m['q3'])}",
                f"{_fmt_ms(m['min'])}–{_fmt_ms(m['max'])}",
                _fmt_ms(m["p95"]),
            ])
        return _table_wrap("lifecycle-table", headers, rows)

    if name == "lifecycle-chart":
        entries = [
            ("Start 1 app (ready)", ss["start"]["1"]["ready_all_s"]["median"] * 1000.0),
            ("Manual restart (1 app)", ss["restart"]["median"] * 1000.0),
            ("Start 10 apps (ready)", ss["start"]["10"]["ready_all_s"]["median"] * 1000.0),
            ("Start 100 apps (ready)", ss["start"]["100"]["ready_all_s"]["median"] * 1000.0),
            ("Crash recovery (500 ms delay)", ss["crash"]["median"] * 1000.0),
        ]
        items = [(lbl, val, f"{val:.1f}") for lbl, val in entries]
        desc = ", ".join(f"{lbl} {txt} ms" for lbl, _, txt in items) + "."
        return _bar_svg("lifecycle-chart", "Median lifecycle latencies (standard run)", desc, items, "ms")

    if name == "crash-table":
        app_c = cs["recovery"]["app_crash"]
        dae_c = cs["recovery"]["daemon_crash"]
        af = cs["app_final"]
        dr = cs["daemon_recovery"]
        headers = ["Metric", "Measured result"]
        rows = [
            ("Scenario duration", f"{cs['duration_s']:.2f} s"),
            (
                "App crash recovery (valid / failed)",
                f"{app_c['n_valid']} / {app_c['n_failed']} — p50 {_fmt_ms(app_c['median'], 2)} ms, "
                f"p95 {_fmt_ms(app_c['p95'], 2)} ms, range {_fmt_ms(app_c['min'], 2)}–{_fmt_ms(app_c['max'], 2)} ms",
            ),
            (
                f"Daemon crash recovery ({cm['settings']['daemon_recovery_apps']} apps, valid / failed)",
                f"{dae_c['n_valid']} / {dae_c['n_failed']} — range {_fmt_ms(dae_c['min'], 2)}–{_fmt_ms(dae_c['max'], 2)} ms",
            ),
            ("Open file descriptors (start to end)", f"{af['fds_start']} to {af['fds_end']} ({af['leaked_fds']} leaked)"),
            (
                "Leaked processes (app phase / after shutdown)",
                f"{af['leaked_processes']} / {cs['leaked_processes_after_shutdown']}",
            ),
            (
                "Duplicate / orphan fixture processes",
                f"{dr['duplicate_processes']} / {dr['orphan_processes']}",
            ),
            (
                "Registry state intact and all apps ready",
                f"{str(dr['state_intact']).lower()} / {str(cs['final']['all_ready']).lower()}",
            ),
            ("Alarms", str(len(cs["alarms"]))),
        ]
        return _table_wrap("crash-table", headers, rows)

    if name == "soak-table":
        first = ks["first"]
        last = ks["last"]
        fd = first["disk_bytes"]
        ld = last["disk_bytes"]
        sf = ks["status_first_hour"]
        sl = ks["status_last_hour"]
        ch = ks["recovery"]["churn"]
        ac = ks["recovery"]["app_crash"]
        slope_hr = ks["rss_slope_kb_per_s"] * 3600.0
        alarm_count = len(kt["alarms"])
        alarm_text = (
            f"{alarm_count} (no trend alarms over {_fmt_int(kt['samples'])} samples)"
            if alarm_count == 0
            else f"{alarm_count} alarms"
        )
        headers = ["Metric", "Measured result"]
        rows = [
            ("Duration", f"{ks['duration_s']:.2f} s ({ks['duration_s'] / 3600.0:.0f} h, publishable={str(km['settings']['publishable']).lower()})"),
            (
                "Samples (total / post-warmup trend)",
                f"{_fmt_int(ks['samples'])} / {_fmt_int(ks['trend_samples'])} ({ks['missing_status_samples']} failed probes)",
            ),
            ("Trend alarms (trend.json)", alarm_text),
            (
                "Daemon RSS (start to end)",
                f"{_fmt_int(first['rss_kb'])} to {_fmt_int(last['rss_kb'])} KiB "
                f"({_fmt_mib(first['rss_kb'])} to {_fmt_mib(last['rss_kb'])} MiB)",
            ),
            (
                "Daemon PSS (start to end)",
                f"{_fmt_int(first['pss_kb'])} to {_fmt_int(last['pss_kb'])} KiB "
                f"({_fmt_mib(first['pss_kb'])} to {_fmt_mib(last['pss_kb'])} MiB)",
            ),
            ("Daemon RSS slope", f"{slope_hr:.2f} KiB/hour"),
            ("Open file descriptors (start to end)", f"{first['fds']} to {last['fds']}"),
            ("Threads (start to end)", f"{first['threads']} to {last['threads']}"),
            (
                "Disk growth total (db / wal / logs / audit / other)",
                f"{ld['total'] - fd['total']:+,} B "
                f"(db {ld['db'] - fd['db']:+,} B, wal {ld['wal'] - fd['wal']:+,} B, "
                f"logs {ld['logs'] - fd['logs']:+,} B, audit {ld['audit'] - fd['audit']:+,} B, "
                f"other {ld['other'] - fd['other']:+,} B)",
            ),
            (
                "Status latency — first hour",
                f"p50 {_fmt_ms(sf['median'], 2)} ms, p95 {_fmt_ms(sf['p95'], 2)} ms (n={sf['n_valid']} / {sf['n_failed']})",
            ),
            (
                "Status latency — last hour",
                f"p50 {_fmt_ms(sl['median'], 2)} ms, p95 {_fmt_ms(sl['p95'], 2)} ms (n={sl['n_valid']} / {sl['n_failed']})",
            ),
            (
                "Scheduled churn restarts (valid / failed)",
                f"{_fmt_int(ch['n_valid'])} / {ch['n_failed']} — p50 {_fmt_ms(ch['median'], 2)} ms, "
                f"p95 {_fmt_ms(ch['p95'], 2)} ms, range {_fmt_ms(ch['min'], 2)}–{_fmt_ms(ch['max'], 2)} ms",
            ),
            (
                "Injected app crashes (valid / failed)",
                f"{_fmt_int(ac['n_valid'])} / {ac['n_failed']} — p50 {_fmt_ms(ac['median'], 2)} ms, "
                f"p95 {_fmt_ms(ac['p95'], 2)} ms, range {_fmt_ms(ac['min'], 2)}–{_fmt_ms(ac['max'], 2)} ms",
            ),
            (
                "Final state (all ready / intact / dup / orphan / leaked)",
                f"{str(ks['final']['all_ready']).lower()} / {str(ks['final']['state_intact']).lower()} / "
                f"{ks['final']['duplicate_processes']} / {ks['final']['orphan_processes']} / "
                f"{ks['leaked_processes_after_shutdown']}",
            ),
        ]
        return _table_wrap("soak-table", headers, rows)

    if name == "soak-chart":
        first = ks["first"]
        last = ks["last"]
        items = [
            ("RSS start", first["rss_kb"] / 1024.0, f"{first['rss_kb'] / 1024.0:.2f}"),
            ("RSS end (24 h)", last["rss_kb"] / 1024.0, f"{last['rss_kb'] / 1024.0:.2f}"),
            ("PSS start", first["pss_kb"] / 1024.0, f"{first['pss_kb'] / 1024.0:.2f}"),
            ("PSS end (24 h)", last["pss_kb"] / 1024.0, f"{last['pss_kb'] / 1024.0:.2f}"),
        ]
        desc = ", ".join(f"{lbl} {txt} MiB" for lbl, _, txt in items) + "."
        return _bar_svg("soak-chart", "24-hour soak daemon memory (start vs end)", desc, items, "MiB", max_value=24.0)

    if name == "comparators":
        headers = ["Manager", "Status on this host", "Note"]
        rows = [
            [
                f"OxidePM {sm['oxidepm_version']}",
                "Measured",
                "Standard, crash-recovery, and publishable soak tables above",
            ]
        ]
        for comp, status in COMPARATORS:
            rows.append([
                comp,
                status,
                "Only OxidePM ran in this harness on this host. Upstream or other-host numbers are not repeated here.",
            ])
        return _table_wrap("comparators", headers, rows)

    if name == "raw-files":
        headers = ["File", "Scenario", "Bytes", "Date (UTC)", "SHA-256"]
        rows = []
        for entry in mf["files"]:
            href = f"/assets/benchmarks/{entry['path']}"
            link = f'<a href="{esc(href)}"><code>{esc(entry["path"])}</code></a>'
            rows.append([
                ("raw", link),
                entry["scenario"],
                _fmt_int(entry["bytes"]),
                entry["date"],
                ("raw", f'<code class="bench-hash">{esc(entry["sha256"])}</code>'),
            ])
        manifest_link = '<a href="/assets/benchmarks/manifest.json"><code>manifest.json</code></a>'
        rows.append([
            ("raw", manifest_link),
            "index",
            "–",
            sm["created_utc"],
            ("raw", "<span>Lists every file above with checksums and harness commit</span>"),
        ])
        return _table_wrap("raw-files", headers, rows)

    if name == "reproduce":
        scales = sm["settings"]["scales"]
        m_cpus = sm["manager_cpus"]
        p_cpus = sm["probe_cpus"]
        seed = sm["settings"]["seed"]
        warmup = int(km["settings"]["trend_warmup_seconds"])
        cmds = "\n".join([
            "cargo build --release -p oxidepm -p oxidepmd",
            f"python3 bench/bench.py --bin-dir target/release --manager-cpus {m_cpus} --probe-cpus {p_cpus} \\",
            f"  --seed {seed} --work /var/tmp/oxb-std --out results/standard --scenario standard --scales {scales}",
            f"python3 bench/bench.py --bin-dir target/release --manager-cpus {m_cpus} --probe-cpus {p_cpus} \\",
            f"  --seed {seed} --work /var/tmp/oxb-crash --out results/crash-recovery --scenario crash-recovery",
            f"python3 bench/bench.py --bin-dir target/release --manager-cpus {m_cpus} --probe-cpus {p_cpus} \\",
            f"  --seed {seed} --work /var/tmp/oxb-soak --out results/soak --scenario soak --publishable \\",
            f"  --trend-warmup-seconds {warmup}",
        ])
        fid = "bench-repro-cmd"
        return (
            f'<figure class="blueprint codefig" data-bench="reproduce">{corners()}'
            '<div class="bar"><span>Reproduce with bench/bench.py (Linux, offline)</span>'
            f'<button type="button" class="btn btn-ghost" data-copy="{fid}" '
            'data-copy-message="Copied to clipboard"><span data-copy-label>Copy</span></button></div>'
            f'<pre><code id="{fid}">{esc(cmds)}</code></pre></figure>'
        )

    raise SystemExit(f"unknown benchmark block: {name}")


def resolve(text, root):
    if "{{bench:" not in text:
        return text
    data = load_dataset(root)
    return TOKEN.sub(lambda m: render_block(m.group(1), data), text)


class _BenchPageScanner(HTMLParser):
    VOID = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.main_depth = 0
        self.bench_depth = 0
        self.bench_blocks = 0
        self.outside_text = []
        self.all_main_text = []
        self.svg_issues = []
        self._svg_stack = []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        is_main = tag == "main"
        is_bench = "data-bench" in attr_map
        if is_main:
            self.main_depth += 1
        if is_bench and self.main_depth > 0:
            self.bench_depth += 1
            self.bench_blocks += 1

        if self.bench_depth > 0 and tag == "svg":
            info = {
                "role": attr_map.get("role"),
                "width": attr_map.get("width"),
                "height": attr_map.get("height"),
                "viewBox": attr_map.get("viewbox"),
                "has_title": False,
                "has_desc": False,
            }
            self._svg_stack.append(info)
        elif self._svg_stack:
            if tag == "title":
                self._svg_stack[-1]["has_title"] = True
            elif tag == "desc":
                self._svg_stack[-1]["has_desc"] = True
            elif tag == "script":
                self.svg_issues.append("generated benchmark SVG must not contain <script>")
            for attr_name in ("fill", "stroke"):
                val = attr_map.get(attr_name, "")
                if val and "#" in val:
                    self.svg_issues.append(f"generated benchmark SVG uses hard-coded colour {val!r}")

        if tag not in self.VOID:
            self.stack.append((tag, is_main, is_bench))

    def handle_endtag(self, tag):
        if not self.stack:
            return
        popped_tag, is_main, is_bench = self.stack.pop()
        if popped_tag == "svg" and self._svg_stack:
            info = self._svg_stack.pop()
            if info["role"] != "img":
                self.svg_issues.append("generated benchmark SVG missing role='img'")
            if not (info["width"] and info["height"] and info["viewBox"]):
                self.svg_issues.append("generated benchmark SVG missing width, height, or viewBox")
            if not info["has_title"] or not info["has_desc"]:
                self.svg_issues.append("generated benchmark SVG missing <title> or <desc>")
        if is_bench and self.bench_depth > 0:
            self.bench_depth -= 1
        if is_main and self.main_depth > 0:
            self.main_depth -= 1

    def handle_data(self, data):
        if self.main_depth <= 0:
            return
        if self.stack and self.stack[-1][0] in {"script", "style"}:
            return
        self.all_main_text.append(data)
        if self.bench_depth <= 0:
            self.outside_text.append(data)


def verify_page_html(rel, text, comparators_measured=None):
    problems = []
    if TOKEN.search(text):
        problems.append(f"{rel}: benchmarks: unresolved bench placeholder")
    scanner = _BenchPageScanner()
    scanner.feed(text)
    scanner.close()

    if scanner.bench_blocks == 0:
        problems.append(f"{rel}: benchmarks: page has no generated data-bench blocks")

    outside = " ".join(scanner.outside_text)
    for match in DIGIT_UNIT_RE.finditer(outside):
        problems.append(f"{rel}: benchmarks: measurement {match.group(0)!r} appears outside generated block")

    all_text = " ".join(scanner.all_main_text)
    for match in BANNED_CLAIMS_RE.finditer(all_text):
        problems.append(f"{rel}: claims: banned word {match.group(0)!r}")

    if not comparators_measured:
        for match in UNMEASURED_COMP_RE.finditer(all_text):
            problems.append(f"{rel}: claims: comparative phrase {match.group(0)!r} without same-host comparators")

    for issue in scanner.svg_issues:
        problems.append(f"{rel}: benchmarks: {issue}")
    return problems


def verify(root, out, require_page=False):
    """Verify benchmark dataset integrity, copied assets, and built /benchmarks/ page."""
    root = Path(root).resolve()
    out = Path(out).resolve()
    src = bench_dir(root)
    problems = []

    manifest_path = src / "manifest.json"
    if not manifest_path.is_file():
        return ["src/benchmarks/manifest.json: benchmarks: missing manifest"]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        return [f"src/benchmarks/manifest.json: benchmarks: {err}"]

    if manifest.get("schema") != 1:
        problems.append("src/benchmarks/manifest.json: benchmarks: expected schema 1")
    for key in ("oxidepm_version", "harness_commit", "files"):
        if not manifest.get(key):
            problems.append(f"src/benchmarks/manifest.json: benchmarks: missing {key}")

    check_output = require_page or (out / "benchmarks").exists() or (out / "assets" / "benchmarks").exists()
    out_manifest = out / "assets" / "benchmarks" / "manifest.json"
    if check_output and not out_manifest.is_file():
        problems.append("assets/benchmarks/manifest.json: benchmarks: missing built manifest")

    for entry in manifest.get("files", []):
        rel = entry.get("path", "")
        src_file = src / rel
        out_file = out / "assets" / "benchmarks" / rel
        if not src_file.is_file():
            problems.append(f"src/benchmarks/{rel}: benchmarks: missing raw data file")
            continue
        raw_bytes = src_file.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != entry.get("sha256"):
            problems.append(f"src/benchmarks/{rel}: benchmarks: sha256 mismatch")
        if PRIVATE_ID_RE.search(raw_bytes.decode("utf-8", errors="replace")):
            problems.append(f"src/benchmarks/{rel}: benchmarks: private or host identifier found")
        if check_output:
            if not out_file.is_file():
                problems.append(f"assets/benchmarks/{rel}: benchmarks: missing copied output file")
            elif out_file.read_bytes() != raw_bytes:
                problems.append(f"assets/benchmarks/{rel}: benchmarks: copied file differs from source")

    try:
        data = load_dataset(root)
        if not data["soak_manifest"].get("settings", {}).get("publishable"):
            problems.append("src/benchmarks/soak/manifest.json: benchmarks: soak is not publishable")
        if data["soak_trend"].get("alarms"):
            problems.append("src/benchmarks/soak/trend.json: benchmarks: soak has trend alarms")
        if data["soak_summary"].get("alarms"):
            problems.append("src/benchmarks/soak/summary.json: benchmarks: soak summary has alarms")
        for label, m in (("crash-recovery", data["crash_manifest"]), ("soak", data["soak_manifest"])):
            load_start = m.get("load_1m_start")
            if load_start is not None and load_start > 4.0:
                problems.append(f"src/benchmarks/{label}/manifest.json: benchmarks: host overloaded ({load_start})")
    except (OSError, json.JSONDecodeError, KeyError) as err:
        problems.append(f"src/benchmarks: benchmarks: invalid dataset ({err})")

    if check_output:
        page_path = out / "benchmarks" / "index.html"
        if not page_path.is_file():
            problems.append("benchmarks/index.html: benchmarks: missing built benchmarks page")
        else:
            problems += verify_page_html(
                "benchmarks/index.html",
                page_path.read_text(encoding="utf-8"),
                comparators_measured=manifest.get("comparators_measured", []),
            )
    return problems
