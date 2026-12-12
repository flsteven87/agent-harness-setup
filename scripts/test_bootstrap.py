import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import bootstrap
import tomlkit

BASE = """model = "gpt-6.3-astra"
forced_login_method = "chatgpt"

[features]
hooks = true

[[skills.config]]
path = "{HOME}/.agents/skills/teach/SKILL.md"
enabled = false

[mcp_servers.refero]
url = "https://api.refero.design/mcp"
"""

LIVE = """# Codex-owned comment
model = "gpt-5"
features.goals = true
notify = ["host-app"]

[[skills.config]]
path = "{HOME}/.agents/skills/wait-what/SKILL.md"
enabled = false

[[skills.config]]
path = "/elsewhere/skill/SKILL.md"
enabled = false

[projects."/work"]
trust_level = "trusted"
"""


class BootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        bootstrap.HOME = self.home
        bootstrap.AGENTS = self.home / ".agents"
        bootstrap.CODEX = self.home / ".codex"
        (bootstrap.AGENTS / "codex").mkdir(parents=True)
        (bootstrap.AGENTS / "codex/config.base.toml").write_text(BASE)
        self.target = bootstrap.AGENTS / "PROFILE.md"
        self.target.write_text("profile\n")

    def prepare_claude(self):
        source = Path(__file__).resolve().parents[1]
        self.claude = self.home / ".claude"
        self.enterContext(patch.object(bootstrap, "CLAUDE", self.claude))
        shutil.copytree(source / "claude", bootstrap.AGENTS / "claude")
        skills = bootstrap.AGENTS / "skills"
        skills.mkdir()
        shutil.copyfile(source / "skills/.claude-skip", skills / ".claude-skip")
        for name in ("handoff", "ship"):
            (skills / name).mkdir()
            (skills / name / "SKILL.md").touch()

    def test_claude_links_only_the_canonical_sibling_and_respects_exclusions(self):
        self.prepare_claude()
        skills = bootstrap.AGENTS / "skills"
        (skills / "old-name").symlink_to("handoff")
        (skills / "other-ship").symlink_to("ship")
        pairs = bootstrap.claude_links()
        self.assertEqual({p.name for p in pairs if p.parent == self.claude / "skills"}, {"handoff"})

    def test_retired_shared_link_blocks_install_and_external_links_are_untouched(self):
        self.prepare_claude()
        links = self.claude / "skills"
        links.mkdir(parents=True)
        retired = links / "retired"
        retired.symlink_to(bootstrap.AGENTS / "skills/retired")
        external = links / "plugin"
        external.symlink_to(self.home / "external/plugin")
        for check in (True, False):
            report = bootstrap.Report(check=check)
            bootstrap.sync_claude(report, links_only=True)
            self.assertEqual(len(report.conflicts), 1)
            self.assertIn(str(retired), report.conflicts[0])
            self.assertFalse((self.claude / "CLAUDE.md").exists())
            self.assertTrue(retired.is_symlink() and external.is_symlink())

    def test_claude_one_checkout_preserves_local_state(self):
        self.prepare_claude()
        preview = bootstrap.Report(check=True)
        bootstrap.sync_claude(preview)
        self.assertTrue(preview.drift)
        self.assertFalse(self.claude.exists())
        with patch.object(bootstrap, "install_claude_plugins") as plugins:
            report = bootstrap.Report(check=False)
            bootstrap.sync_claude(report)
            self.assertFalse(report.conflicts)
            plugins.assert_called_once()
            self.assertFalse((self.claude / ".git").exists())
            self.assertTrue((self.claude / "skills/handoff").is_symlink())
            self.assertFalse((self.claude / "skills/ship").exists())
            for name in ("commands/deliver.md", "hooks/pre_bash_guard.py", "CLAUDE.md", "setup.sh"):
                self.assertEqual((self.claude / name).resolve(), (bootstrap.AGENTS / "claude" / name).resolve())
            settings = self.claude / "settings.json"
            self.assertFalse(settings.is_symlink())
            settings.write_text('{"theme":"local"}')
            bootstrap.sync_claude(report)
            plugins.assert_called_once()
            self.assertEqual(settings.read_text(), '{"theme":"local"}')
            self.assertNotEqual((bootstrap.AGENTS / "claude/settings.json").read_bytes(), settings.read_bytes())
            check = bootstrap.Report(check=True)
            bootstrap.sync_claude(check)
            self.assertFalse(check.drift or check.conflicts)

    def test_claude_checkout_or_conflicting_hook_blocks_links(self):
        self.prepare_claude()
        for name in (".git", "hooks/pre_bash_guard.py"):
            with self.subTest(name=name):
                path = self.claude / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("preserve")
                report = bootstrap.Report(check=False)
                bootstrap.sync_claude(report)
                self.assertTrue(report.conflicts)
                self.assertFalse((self.claude / "CLAUDE.md").exists())
                self.assertEqual(path.read_text(), "preserve")
                path.unlink()

    def test_missing_path_becomes_a_relative_link(self) -> None:
        path = self.home / ".codex/AGENTS.md"
        report = bootstrap.Report(check=False)
        bootstrap.ensure_link(path, self.target, report)
        self.assertTrue(path.is_symlink())
        self.assertEqual(str(path.readlink()), "../.agents/PROFILE.md")
        self.assertEqual(report.conflicts, [])

    def test_identical_file_becomes_a_link_and_different_file_is_a_conflict(self) -> None:
        same, other = self.home / "same.md", self.home / "other.md"
        same.write_text("profile\n")
        other.write_text("local edits\n")
        report = bootstrap.Report(check=False)
        bootstrap.ensure_link(same, self.target, report)
        bootstrap.ensure_link(other, self.target, report)
        self.assertTrue(same.is_symlink())
        self.assertFalse(other.is_symlink())
        self.assertEqual(other.read_text(), "local edits\n")
        self.assertEqual(len(report.conflicts), 1)

    def test_check_mode_reports_without_writing(self) -> None:
        path = self.home / ".codex/AGENTS.md"
        report = bootstrap.Report(check=True)
        bootstrap.ensure_link(path, self.target, report)
        self.assertFalse(path.exists())
        self.assertEqual(len(report.drift), 1)

    def test_config_merge_sets_shared_keys_and_keeps_codex_owned_ones(self) -> None:
        config = self.home / ".codex/config.toml"
        config.parent.mkdir()
        config.write_text(LIVE.replace("{HOME}", str(self.home)))
        bootstrap.sync_codex_config(bootstrap.Report(check=False))
        text = config.read_text()
        merged = tomlkit.parse(text)
        self.assertIn("# Codex-owned comment", text)
        self.assertEqual(merged["model"], "gpt-6.3-astra")
        self.assertEqual(merged["forced_login_method"], "chatgpt")
        self.assertEqual(merged["notify"], ["host-app"])
        self.assertTrue(merged["features"]["goals"])
        self.assertTrue(merged["features"]["hooks"])
        self.assertEqual(merged["projects"]["/work"]["trust_level"], "trusted")
        self.assertEqual(merged["mcp_servers"]["refero"]["url"], "https://api.refero.design/mcp")
        paths = [entry["path"] for entry in merged["skills"]["config"]]
        self.assertEqual(paths, ["/elsewhere/skill/SKILL.md", f"{self.home}/.agents/skills/teach/SKILL.md"])
        self.assertTrue((config.parent / "config.toml.before-bootstrap").is_file())

        report = bootstrap.Report(check=True)
        bootstrap.sync_codex_config(report)
        self.assertEqual(report.drift, [])

    def test_missing_config_is_created_from_the_base(self) -> None:
        bootstrap.sync_codex_config(bootstrap.Report(check=False))
        created = tomlkit.parse((self.home / ".codex/config.toml").read_text())
        self.assertEqual(created["forced_login_method"], "chatgpt")

    def test_orca_retains_its_speed_while_native_uses_the_shared_tier(self):
        source = Path(__file__).resolve().parents[1] / "codex/config.base.toml"
        shutil.copyfile(source, bootstrap.AGENTS / "codex/config.base.toml")
        for home, tier in ((bootstrap.CODEX, "default"), (self.home / "account", "fast")):
            home.mkdir()
            config = home / "config.toml"
            config.write_text('service_tier = "fast"\n')
            bootstrap.sync_codex_config(bootstrap.Report(check=False), home=home, models_only=True)
            values = tomlkit.parse(config.read_text())
            self.assertEqual(values["service_tier"], tier)
            self.assertEqual(values["model"], "gpt-6.3-astra")
            self.assertEqual(values["model_reasoning_effort"], "medium")

    def test_models_only_tracks_new_releases_and_preserves_host_config(self):
        source = Path(__file__).resolve().parents[1] / "codex"
        shutil.copytree(source, bootstrap.AGENTS / "codex", dirs_exist_ok=True)
        native = self.home / ".codex"
        account = self.home / "Library/Application Support/orca/codex-accounts/test/home"
        for home in (native, account):
            home.mkdir(parents=True)
            (home / "config.toml").write_text(LIVE)
        rows = [{"slug": slug, "visibility": "list"} for slug in
                ("gpt-9.10-astra", "gpt-9.9-astra", "gpt-9-luna", "gpt-10-luna-preview")]
        with patch("bootstrap.catalog", return_value=rows), patch("pathlib.Path.home", return_value=self.home):
            bootstrap.sync_models(bootstrap.Report(check=False), models_only=True)
            self.assertEqual((account / "config.toml").read_text(), LIVE)
            report = bootstrap.Report(check=True)
            bootstrap.sync_models(report, models_only=True, include_orca=True)
            self.assertTrue(report.drift)
            self.assertTrue((native / "agents").exists())
            for major in (9, 10):
                rows.extend({"slug": f"gpt-{major}-{family}", "visibility": "list"} for family in ("astra", "luna"))
                report = bootstrap.Report(check=False)
                bootstrap.sync_models(report, models_only=True, include_orca=True)
                self.assertEqual(report.conflicts, [])
                astra = "gpt-9.10-astra" if major == 9 else "gpt-10-astra"
                for home in (native, account):
                    config = tomlkit.parse((home / "config.toml").read_text())
                    self.assertEqual(config["model"], astra)
                    self.assertEqual(config["forced_login_method"], "chatgpt")
                    self.assertEqual(config["notify"], ["host-app"])
                    self.assertNotIn("approval_policy", config)
                for role, slug, effort in (("researcher", f"gpt-{major}-luna", "max"), ("explorer", astra, "low")):
                    agent = tomlkit.parse((native / f"agents/{role}.toml").read_text())
                    self.assertEqual((agent["model"], agent["model_reasoning_effort"]), (slug, effort))
            with self.assertRaisesRegex(RuntimeError, "gpt-10-astra"):
                with patch("bootstrap.catalog", return_value=rows[:3]):
                    bootstrap.sync_models(bootstrap.Report(check=False), models_only=True, include_orca=True)
            self.assertEqual(tomlkit.parse((native / "config.toml").read_text())["model"], "gpt-10-astra")

    def test_inconsistent_catalogs_leave_roles_and_settings_untouched(self):
        other = self.home / "Library/Application Support/orca/codex-accounts/other/home/config.toml"
        other.parent.mkdir(parents=True)
        other.write_text(LIVE)
        def rows(major):
            return [{"slug": f"gpt-{major}-{family}", "visibility": "list"} for family in ("astra", "luna")]
        with patch("bootstrap.catalog", side_effect=[rows(9), rows(10)]), patch("pathlib.Path.home", return_value=self.home):
            with self.assertRaisesRegex(RuntimeError, "disagree"):
                bootstrap.sync_models(bootstrap.Report(check=False), models_only=True, include_orca=True)
        self.assertEqual(other.read_text(), LIVE)
        self.assertFalse(bootstrap.CODEX.exists())

    def commit_rules(self, text: str) -> Path:
        source = bootstrap.AGENTS / "codex/rules/default.rules"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(text)
        git = ["git", "-C", str(bootstrap.AGENTS)]
        if not (bootstrap.AGENTS / ".git").exists():
            subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "rules"], check=True)
        return source

    def test_copy_follows_the_repository_and_protects_host_edits(self) -> None:
        source = self.commit_rules("v1\n")
        host = self.home / ".codex/rules/default.rules"
        bootstrap.ensure_copy(host, source, bootstrap.Report(check=False))
        self.assertFalse(host.is_symlink())
        self.assertEqual(host.read_text(), "v1\n")

        self.commit_rules("v2\n")
        bootstrap.ensure_copy(host, source, bootstrap.Report(check=False))
        self.assertEqual(host.read_text(), "v2\n")

        host.write_text("v2 plus a host approval\n")
        report = bootstrap.Report(check=False)
        bootstrap.ensure_copy(host, source, report)
        self.assertEqual(host.read_text(), "v2 plus a host approval\n")
        self.assertEqual(len(report.conflicts), 1)

    def test_symlinked_copy_target_becomes_a_regular_file(self) -> None:
        source = self.commit_rules("v1\n")
        host = self.home / ".codex/rules/default.rules"
        host.parent.mkdir(parents=True)
        host.symlink_to(source)
        bootstrap.ensure_copy(host, source, bootstrap.Report(check=False))
        self.assertFalse(host.is_symlink())
        self.assertEqual(host.read_text(), "v1\n")


if __name__ == "__main__":
    unittest.main()
