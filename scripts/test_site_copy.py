import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import build
import check


class SiteCopy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name)
        subprocess.run([sys.executable, build.ROOT / "scripts/build.py", "--out", cls.out],
                       check=True, capture_output=True, text=True)

    def test_reload_descriptions_cover_rolling_reload(self):
        routes = ("index.html", "docs/commands/overview/index.html",
                  "docs/commands/start-stop-restart/index.html", "docs/getting-started/first-app/index.html",
                  "docs/configuration/restarts/index.html", "docs/compare/oxidepm-and-pm2/index.html")
        for route in routes:
            with self.subTest(route=route):
                text = (self.out / route).read_text()
                self.assertIn("cluster instances one at a time", text)
                self.assertNotRegex(text.lower(), r"zero[- ]downtime|uninterrupted service")
        notes = (self.out / "docs/configuration/restarts.md").read_text()
        for detail in ("In 0.4.0", "In 0.5.0", "at least two running", "external router",
                       "drain_cmd", "ready_cmd", "falls back to a restart"):
            self.assertIn(detail, notes)

    def test_security_summary_preserves_the_actual_boundary(self):
        page = (self.out / "security/index.html").read_text()
        for detail in ("same Linux UID", "restricts unix connect", "literal environment values",
                       "before execution", "/docs/ai-safety/audit-log/#written-before-it-runs"):
            self.assertIn(detail, page)
        self.assertNotIn("Everything an AI or an adapter asks for is recorded", page)
        self.assertNotIn("same policy, audit log and rate limits as everyone else", page)

    def test_exported_links_keep_working_after_heading_changes(self):
        for name in ("llms.txt", "llms-full.txt"):
            with self.subTest(name=name):
                text = (self.out / name).read_text()
                self.assertIn("/security/#audit", text)
                self.assertIn("/docs/ai-safety/agent-connections/", text)
        self.assertEqual(check.check(self.out), [])

    def test_positioning_is_consistent_across_site_exports(self):
        phrase = "for humans and AI agents to operate infrastructure together"
        page = (self.out / "index.html").read_text()
        self.assertIn(phrase, re.search(r'<meta name="description" content="([^"]+)"', page)[1])
        self.assertIn(phrase, page[page.index("<footer"):])
        for name in ("llms.txt", "llms-full.txt"):
            self.assertIn(phrase, (self.out / name).read_text())

    def test_release_defaults_to_the_current_final_version(self):
        page = (self.out / "index.html").read_text()
        self.assertIn("Installs 0.6.0", page)
        self.assertIn("Linux (x86_64 and aarch64, glibc)", page)
        self.assertIn("0.4.0 was the last macOS release", page)
        for route in ("index.html", "demos/index.html", "docs/getting-started/upgrade/index.html", "llms.txt",
                      "llms-full.txt"):
            with self.subTest(route=route):
                self.assertNotIn("pre-release", (self.out / route).read_text())
        install_versions = set(re.findall(r"oxidepm update --version ([0-9.]+(?:-rc\.[0-9]+)?)",
                                          (self.out / "llms-full.txt").read_text()))
        self.assertEqual(install_versions, {"0.6.0"})

    def test_preview_adapters_are_listed_apart_from_the_bundle(self):
        page = (self.out / "adapters/index.html").read_text()
        bundled, _, preview = page.partition('<section id="preview-adapters"')
        self.assertIn("Preview adapters (build from source)", preview)
        for name in ("mcp", "secrets", "repo", "privilege-rules", "relay"):
            with self.subTest(name=name):
                self.assertIn(f'<h3 class="acard-name">{name}</h3>', preview)
                self.assertNotIn(f"<h2>{name}</h2>", bundled)
                self.assertNotIn(f"oxidepm adapter import {name} --enable", page)
        self.assertEqual(page.count("data-card "), len(json.loads((build.SRC / "adapters.json").read_text())))
        self.assertIn("cannot start, stop or change", preview)
        self.assertIn("only a proposal", preview)
        self.assertIn("## Preview adapters (build from source)", (self.out / "llms-full.txt").read_text())

    def test_explainer_remote_provider_states_its_limits(self):
        page = (self.out / "adapters/index.html").read_text()
        bundled, _, preview = page.partition('<section id="preview-adapters"')
        self.assertNotIn("api.anthropic.com", bundled)
        card = preview[preview.index('<h3 class="acard-name">explainer</h3>'):]
        card = card[:card.index("</li>")]
        export = next(line for line in (self.out / "llms-full.txt").read_text().splitlines()
                      if line.startswith("- `explainer` (preview):"))
        for text in (card, export):
            for detail in ("off by default", "typed confirmation", "OXIDEPM_EXPLAINER_API_KEY",
                           "only to api.anthropic.com over HTTPS", "monthly spending cap",
                           "5 USD by default, at most 50 USD"):
                with self.subTest(detail=detail):
                    self.assertIn(detail, text)

    def test_features_of_this_release_are_marked_as_new(self):
        pages = {
            "docs/configuration/clusters.md": ("oxidepm scale", "reported, not rolled back", "--dry-run"),
            "docs/configuration/environment-and-hooks.md": ("[apps.secret_env]", "same Linux user", "Only a person"),
            "docs/commands/json-output.md": ("open_fds",),
            "docs/adapter-protocol/messages.md": ("provider.secret",),
            "docs/adapter-protocol/host-api.md": ("audit.tail", "audit.verify"),
            "docs/recipes/agent-fleet.md": ("built from source", "not in the release bundle"),
            "docs/recipes/agents-without-keys.md": ("built from source", "release bundle"),
        }
        for route, details in pages.items():
            with self.subTest(route=route):
                text = (self.out / route).read_text()
                self.assertIn("**New in 0.6.0.**", text)
                html = (self.out / route.replace(".md", "/index.html")).read_text()
                self.assertNotRegex(html, r"\]\((/|#|https:)")
                for detail in details:
                    self.assertIn(detail, text)
        self.assertIn("These pages cover OxidePM 0.6.0.", (self.out / "docs/index.html").read_text())

    def test_no_page_still_describes_a_release_candidate_as_current(self):
        for path in sorted(self.out.rglob("*")):
            if path.suffix not in (".html", ".md", ".txt", ".json", ".xml"):
                continue
            with self.subTest(path=str(path.relative_to(self.out))):
                self.assertNotIn("0.6.0-rc", path.read_text())

    def test_ai_tier_descriptions_include_scale(self):
        security = (self.out / "security/index.html").read_text()
        self.assertIn(
            "<code>stop, restart, reload, scale, reap, hold, release, save, resurrect, approval.request, approval.cancel, approval.consume</code>",
            security,
        )
        for route in ("docs/ai-safety/permission-tiers.md", "docs/ai-safety/safe-use.md",
                      "docs/ai-safety/protected-apps.md"):
            with self.subTest(route=route):
                self.assertIn("scale", (self.out / route).read_text())
        for route, sentence in (
                ("security/index.html", "AI actors may stop, restart, reload and scale it"),
                ("security/index.html", "can’t stop, restart, reload or scale it"),
                ("docs/configuration/apps.md", "AI actors may stop, restart and reload the app, and scale a cluster."),
                ("docs/compare/oxidepm-and-pm2.md", "restart, reload or scale named apps"),
                ("index.html", "restart, reload or scale individually named apps")):
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, (self.out / route).read_text())

    def test_command_overview_and_dry_run_name_scale(self):
        overview = (self.out / "docs/commands/overview.md").read_text()
        self.assertIn("| `scale <cluster> <n>` |", overview)
        dry_run = (self.out / "docs/commands/dry-run.md").read_text()
        planned = next(line for line in dry_run.splitlines() if "answers with a plan:" in line)
        self.assertIn("`scale`", planned)

    def test_tier_tables_cover_reap_holds_and_audit_requests(self):
        docs = (self.out / "docs/ai-safety/permission-tiers.md").read_text()
        rows = [line.split("|")[1:4] for line in docs.splitlines() if line.startswith("| ")]
        rows = [[cell.strip() for cell in row] for row in rows]
        by_request = {name: (tier, who) for tier, requests, who in rows
                      for name in re.findall(r"`([^`]+)`", requests)}
        for name in ("reap --list", "audit.tail", "audit.verify"):
            with self.subTest(name=name):
                self.assertEqual(by_request[name][0], "safe")
                self.assertTrue(by_request[name][1].startswith("Yes"))
        self.assertEqual(by_request["reap"][0], "caution")
        self.assertIn("`ai_control`", by_request["reap"][1])
        for name in ("hold", "release"):
            with self.subTest(name=name):
                self.assertEqual(by_request[name][0], "caution")
                self.assertTrue(by_request[name][1].startswith("Never."))
        security = (self.out / "security/index.html").read_text()
        self.assertIn(
            "<code>status, status_snapshot, show, describe, logs, daemon_status, ping, hello, reap --list, audit.tail, audit.verify, approvals list, approvals show, adapter list, adapter info</code>",
            security,
        )
        self.assertIn("<code>hold</code> and <code>release</code> are always refused", security)

    def test_permission_tiers_match_daemon_policy(self):
        docs = (self.out / "docs/ai-safety/permission-tiers.md").read_text()
        rows = [line.split("|")[1:4] for line in docs.splitlines() if line.startswith("| ")]
        rows = [[cell.strip() for cell in row] for row in rows]
        by_request = {name: (tier, who) for tier, requests, who in rows
                      for name in re.findall(r"`([^`]+)`", requests)}
        for name in ("status_snapshot", "daemon_status", "approvals list", "approvals show",
                     "adapter list", "adapter info"):
            with self.subTest(safe=name):
                self.assertEqual(by_request[name][0], "safe")
                self.assertTrue(by_request[name][1].startswith("Yes"))
        for name in ("approval.request", "approval.cancel", "approval.consume"):
            with self.subTest(caution_approval=name):
                self.assertEqual(by_request[name][0], "caution")
                self.assertTrue(by_request[name][1].startswith("Yes"))
        for name in ("save", "resurrect"):
            with self.subTest(caution_global=name):
                self.assertEqual(by_request[name][0], "caution")
                self.assertTrue(by_request[name][1].startswith("Never."))
        for name in ("policy set", "approvals approve", "approvals deny", "describe --reveal",
                     "adapter install", "adapter enable", "adapter disable", "adapter remove",
                     "adapter rollback", "adapter index.update"):
            with self.subTest(dangerous=name):
                self.assertEqual(by_request[name][0], "dangerous")
                self.assertTrue(by_request[name][1].startswith("Never."))
                self.assertIn("Human-only", by_request[name][1])

        security = (self.out / "security/index.html").read_text()
        tier1, _, rest = security.partition("Tier 2")
        tier2, _, tier3 = rest.partition("Tier 3")
        for token in ("status_snapshot", "daemon_status", "approvals list", "approvals show",
                      "adapter list", "adapter info"):
            self.assertIn(token, tier1)
        for token in ("save", "resurrect", "approval.request", "approval.cancel", "approval.consume"):
            self.assertIn(token, tier2)
        for token in ("policy set", "approvals approve", "approvals deny", "describe --reveal",
                      "adapter install/enable/disable/remove/rollback/index.update"):
            self.assertIn(token, tier3)
        self.assertNotIn("kill, save, resurrect", tier3)

        save_doc = (self.out / "docs/commands/save-and-resurrect.md").read_text()
        self.assertIn("global caution requests", save_doc)
        self.assertIn('"tier": "caution"', save_doc)
        self.assertNotIn("Both commands are dangerous requests", save_doc)

    def test_fleet_walkthrough_links_the_recipe_on_main(self):
        for route in ("docs/recipes/agent-fleet/index.html", "docs/recipes/agent-fleet.md"):
            with self.subTest(route=route):
                links = re.findall(r"oxidepm-adapters/blob/([^/]+)/docs/recipes/agent-fleet\.md",
                                   (self.out / route).read_text())
                self.assertTrue(links)
                self.assertEqual(set(links), {"main"})

    def test_widget_and_fleet_state_their_status_and_licence(self):
        page = (self.out / "ui/index.html").read_text()
        for detail in ('href="https://github.com/oxidekit/oxidepm-omarchy"', "not yet in a marketplace listing",
                       'href="https://github.com/oxidekit/oxidepm-fleet"', "source-available", "FSL-1.1-ALv2",
                       "separate from the Apache-2.0 core"):
            self.assertIn(detail, page)

    def test_commands_config_errors_and_adapter_permissions_are_complete(self):
        overview = (self.out / "docs/commands/overview.md").read_text()
        for token in ("`import procfile", "`reap ", "`hold ", "`release ", "`approvals ", "--lanes"):
            with self.subTest(overview=token):
                self.assertIn(token, overview)
        selector_line = next(line for line in overview.splitlines()
                             if "An AI actor may not use `all` or a tag" in line)
        for cmd in ("`stop`", "`restart`", "`reload`", "`scale`", "`reap`"):
            self.assertIn(cmd, selector_line)

        dry_run = (self.out / "docs/commands/dry-run.md").read_text()
        planned = next(line for line in dry_run.splitlines() if "answers with a plan:" in line)
        for cmd in ("`reap`", "`hold`", "`release`"):
            self.assertIn(cmd, planned)
        unsupported = next(line for line in dry_run.splitlines() if "**Unsupported:**" in line)
        for cmd in ("`import procfile`", "`approvals approve`", "`approvals deny`"):
            self.assertIn(cmd, unsupported)

        errors = (self.out / "docs/commands/error-codes.md").read_text()
        for code in ("E_APPROVAL_NOT_FOUND", "E_APPROVAL_EXPIRED", "E_APPROVAL_CONFLICT",
                     "E_SECRET_DENIED", "E_SECRET_UNKNOWN"):
            with self.subTest(code=code):
                self.assertIn(f"| `{code}` |", errors)

        apps_cfg = (self.out / "docs/configuration/apps.md").read_text()
        for key in ("`secret_env`", "`reap_on_exit`", "`reload`"):
            with self.subTest(app_key=key):
                self.assertIn(key, apps_cfg)

        daemon_cfg = (self.out / "docs/configuration/daemon-settings.md").read_text()
        for key in ("`approval_max_ttl_secs`", "`approval_allow_noninteractive`", "`reaper_cgroup`"):
            with self.subTest(daemon_key=key):
                self.assertIn(key, daemon_cfg)

        for route in ("docs/adapters/permissions.md", "docs/adapter-protocol/host-api.md"):
            text = (self.out / route).read_text()
            for detail in ("host.admission", "set_hold", "clear_hold", "scale", "reap",
                           "approval.request", "approval.cancel", "approval.consume",
                           "provider.secret", "approval.decide", "index.update"):
                with self.subTest(route=route, detail=detail):
                    self.assertIn(detail, text)

        adapters_page = (self.out / "adapters/index.html").read_text()
        bundled, _, preview = adapters_page.partition('<section id="preview-adapters"')
        llms_full = (self.out / "llms-full.txt").read_text()
        for name in ("runs", "runs-remote", "runs-upgrade", "sentinel-scan", "unreal"):
            with self.subTest(preview=name):
                self.assertIn(f'<h3 class="acard-name">{name}</h3>', preview)
                self.assertNotIn(f"<h2>{name}</h2>", bundled)
                self.assertIn(f"- `{name}` (preview):", llms_full)
