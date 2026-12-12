import json
import io
import contextlib
import shutil
from unittest.mock import patch
import subprocess
import tempfile
import unittest
from pathlib import Path

import update_external_skills as updater
import validate_skills


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout


def skill_md(name: str, body: str = "Body.\n", gate: bool = False) -> str:
    extra = "disable-model-invocation: true\n" if gate else ""
    return f"---\nname: {name}\ndescription: {name} skill for tests.\n{extra}---\n\n{body}"


class Fixture:
    """An upstream Matt-style repo and a local skills repo synced to its first commit."""

    def __init__(self, root: Path):
        self.upstream = root / "upstream"
        self.local = root / "local"
        for repo in (self.upstream, self.local):
            repo.mkdir()
            sh(repo, "git", "init", "-q", "-b", "main")
            sh(repo, "git", "config", "user.email", "test@example.com")
            sh(repo, "git", "config", "user.name", "Test")
        self.skills: dict[str, dict[str, str]] = {}

    def upstream_commit(self, skills: dict[str, dict[str, str]]) -> str:
        for path in self.upstream.glob("skills/*"):
            subprocess.run(["rm", "-rf", str(path)], check=True)
        for name, files in skills.items():
            for rel, text in files.items():
                target = self.upstream / "skills/engineering" / name / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
        plugin = self.upstream / ".claude-plugin/plugin.json"
        plugin.parent.mkdir(exist_ok=True)
        plugin.write_text(json.dumps({"skills": [f"./skills/engineering/{n}" for n in sorted(skills)]}))
        sh(self.upstream, "git", "add", "-A")
        sh(self.upstream, "git", "commit", "-q", "-m", "upstream")
        return sh(self.upstream, "git", "rev-parse", "HEAD").strip()

    def local_commit(self, skills: dict[str, dict[str, str]], commit: str) -> None:
        for name, files in skills.items():
            for rel, text in files.items():
                target = self.local / "skills" / name / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
        manifest = {
            "skills_cli": "skills@0",
            "matt": {"repo": str(self.upstream), "commit": commit, "exclude": {"handoff": "ours"}},
        }
        (self.local / updater.MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")
        sh(self.local, "git", "add", "-A")
        sh(self.local, "git", "commit", "-q", "-m", "local")

    def read(self, name: str, rel: str = "SKILL.md") -> str:
        return (self.local / "skills" / name / rel).read_text()

    def run(self) -> tuple[int, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = updater.main(["--repo", str(self.local), "--skip-lock", "--commit"])
        return code, json.loads(out.getvalue())


GATE = "policy:\n  allow_implicit_invocation: true\n"


class MattSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        if not validate_skills.DEFAULT_VALIDATOR.is_file():
            self.skipTest("skill-creator validator not installed")
        root = Path(tempfile.mkdtemp(prefix="skills-update-test-"))
        self.addCleanup(shutil.rmtree, root)
        self.fx = Fixture(root)
        self.old = self.fx.upstream_commit(
            {
                "tdd": {"SKILL.md": skill_md("tdd", "one\ntwo\nthree\nfour\nfive\n")},
                "pr": {"SKILL.md": skill_md("pr")},
                "retro": {"SKILL.md": skill_md("retro")},
                "handoff": {"SKILL.md": skill_md("handoff")},
            }
        )

    def sync_local(self, tdd_body: str = "one\ntwo\nthree\nfour\nfive\n", pr_body: str = "Body.\n") -> None:
        self.fx.local_commit(
            {
                "tdd": {"SKILL.md": skill_md("tdd", tdd_body), updater.LOCAL_GATE: GATE},
                "pr": {"SKILL.md": skill_md("pr", pr_body), updater.LOCAL_GATE: GATE},
                "retro": {"SKILL.md": skill_md("retro"), updater.LOCAL_GATE: GATE},
                "handoff": {"SKILL.md": skill_md("handoff", "Our own handoff.\n")},
            },
            self.old,
        )

    def test_unchanged_upstream_is_a_no_op(self) -> None:
        self.sync_local()
        code, report = self.fx.run()
        self.assertEqual(code, 0)
        self.assertIsNone(report["commit"])
        self.assertEqual(report["matt"]["old"], report["matt"]["new"])

    def test_clean_update_add_and_remove_land_in_one_commit(self) -> None:
        self.sync_local()
        new = self.fx.upstream_commit(
            {
                "tdd": {"SKILL.md": skill_md("tdd", "ONE\ntwo\nthree\nfour\nfive\n")},
                "pr": {"SKILL.md": skill_md("pr", "New body.\n")},
                "wizard": {"SKILL.md": skill_md("wizard", gate=True)},
                "handoff": {"SKILL.md": skill_md("handoff", "Upstream handoff v2.\n")},
            }
        )
        code, report = self.fx.run()
        self.assertEqual(code, 0, report)
        self.assertEqual(report["matt"]["updated"], ["pr", "tdd"])
        self.assertEqual(report["matt"]["added"], ["wizard"])
        self.assertEqual(report["matt"]["removed"], ["retro"])
        self.assertIn("ONE", self.fx.read("tdd"))
        self.assertIn("five", self.fx.read("tdd"))
        self.assertEqual(self.fx.read("pr", updater.LOCAL_GATE), GATE)
        self.assertIn("allow_implicit_invocation: false", self.fx.read("wizard", updater.LOCAL_GATE))
        self.assertIn("Our own handoff", self.fx.read("handoff"))
        self.assertFalse((self.fx.local / "skills/retro").exists())
        manifest = json.loads((self.fx.local / updater.MANIFEST).read_text())
        self.assertEqual(manifest["matt"]["commit"], new)
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), "")
        self.assertIsNotNone(report["commit"])

    def test_conflict_keeps_local_copy_and_holds_the_recorded_commit(self) -> None:
        self.sync_local(pr_body="Local body.\n")
        self.fx.upstream_commit(
            {
                "tdd": {"SKILL.md": skill_md("tdd", "one\ntwo\nthree\nfour\nfive\n")},
                "pr": {"SKILL.md": skill_md("pr", "Upstream body.\n")},
                "retro": {"SKILL.md": skill_md("retro")},
            }
        )
        code, report = self.fx.run()
        self.assertEqual(code, 1)
        self.assertIn("matt: pr conflicts in SKILL.md", report["needs_human"])
        self.assertIn("Local body.", self.fx.read("pr"))
        self.assertIsNone(report["commit"])
        manifest = json.loads((self.fx.local / updater.MANIFEST).read_text())
        self.assertEqual(manifest["matt"]["commit"], self.old)

    def test_dirty_skills_stop_before_any_change(self) -> None:
        self.sync_local()
        (self.fx.local / "skills/pr/SKILL.md").write_text("edited\n")
        code, report = self.fx.run()
        self.assertEqual(code, 1)
        self.assertEqual(report["sources"]["matt"]["status"], "blocked")
        self.assertEqual(report["sources"]["matt"]["paths"], ["skills/pr/SKILL.md"])

    def test_conflict_rolls_back_sibling_updates_and_next_run_can_retry(self) -> None:
        self.sync_local(pr_body="Local body.\n")
        self.fx.upstream_commit(
            {
                "tdd": {"SKILL.md": skill_md("tdd", "ONE\ntwo\nthree\nfour\nfive\n")},
                "pr": {"SKILL.md": skill_md("pr", "Upstream body.\n")},
                "retro": {"SKILL.md": skill_md("retro")},
            }
        )
        before = self.fx.read("tdd")
        code, report = self.fx.run()
        self.assertEqual(code, 1, report)
        self.assertEqual(self.fx.read("tdd"), before)
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), "")
        again, report = self.fx.run()
        self.assertEqual(again, 1, report)
        self.assertNotIn("error", report)

    def test_local_replacement_is_outside_upstream_and_dirty_scope(self) -> None:
        self.sync_local(pr_body="Local workflow.\n")
        manifest_path = self.fx.local / updater.MANIFEST
        manifest = json.loads(manifest_path.read_text())
        manifest["matt"]["exclude"]["pr"] = "local workflow owner"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        sh(self.fx.local, "git", "add", updater.MANIFEST)
        sh(self.fx.local, "git", "commit", "-qm", "ownership")
        (self.fx.local / "skills/pr/SKILL.md").write_text(skill_md("pr", "Uncommitted local workflow.\n"))
        self.fx.upstream_commit({"tdd": {"SKILL.md": skill_md("tdd", "new\n")},
                                 "pr": {"SKILL.md": skill_md("pr", "upstream\n")},
                                 "retro": {"SKILL.md": skill_md("retro")}})
        code, report = self.fx.run()
        self.assertEqual(code, 0, report)
        self.assertIn("Uncommitted local workflow", self.fx.read("pr"))
        self.assertIn("new", self.fx.read("tdd"))
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), " M skills/pr/SKILL.md\n")

    def test_valid_source_commits_when_another_source_conflicts(self) -> None:
        self.sync_local(pr_body="Local workflow.\n")
        self.fx.upstream_commit({"tdd": {"SKILL.md": skill_md("tdd", "new\n")},
                                 "pr": {"SKILL.md": skill_md("pr", "upstream\n")},
                                 "retro": {"SKILL.md": skill_md("retro")}})
        config = self.fx.local / updater.MANIFEST
        m = json.loads(config.read_text())
        m["impeccable_claude_agents"] = {"target": "claude/agents"}
        config.write_text(json.dumps(m, indent=2) + "\n")
        sh(self.fx.local, "git", "add", updater.MANIFEST)
        sh(self.fx.local, "git", "commit", "-qm", "agent source")
        def successful_agents(repo, config, report, workdir):
            path = repo / "claude/agents/example.md"
            path.parent.mkdir(parents=True)
            path.write_text("verified agent\n")
        with patch.object(updater, "sync_impeccable_agents", successful_agents):
            code, report = self.fx.run()
        self.assertEqual(code, 1, report)
        self.assertIsNotNone(report["commit"])
        self.assertEqual(report["sources"]["matt"]["status"], "failed")
        self.assertEqual(report["sources"]["impeccable-agents"]["status"], "updated")
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), "")
        self.assertEqual(self.fx.read("tdd"), skill_md("tdd", "one\ntwo\nthree\nfour\nfive\n"))

    def test_successful_lock_source_survives_another_lock_source_failure(self) -> None:
        self.sync_local()
        lock = {"version": 3, "skills": {"alpha": {"sourceUrl": "https://github.com/example/a"},
                                         "beta": {"sourceUrl": "https://github.com/example/b"}}}
        (self.fx.local / ".skill-lock.json").write_text(json.dumps(lock))
        for name in ["alpha", "beta"]:
            path = self.fx.local / "skills" / name / "SKILL.md"
            path.parent.mkdir()
            path.write_text(skill_md(name))
        sh(self.fx.local, "git", "add", "skills", ".skill-lock.json")
        sh(self.fx.local, "git", "commit", "-qm", "lock sources")
        def update(repo, cli, report, names):
            name = names[0]
            (repo / "skills" / name / "SKILL.md").write_text(skill_md(name, "updated\n"))
            path = repo / ".skill-lock.json"
            lock = json.loads(path.read_text())
            lock["skills"][name]["verified"] = True
            path.write_text(json.dumps(lock))
            if name == "alpha":
                raise RuntimeError("fixture source failure")
        out = io.StringIO()
        with patch.object(updater, "update_lock_skills", update), patch.object(updater, "verify_lock_source", return_value={"verified": True}), contextlib.redirect_stdout(out):
            code = updater.main(["--repo", str(self.fx.local), "--commit"])
        report = json.loads(out.getvalue())
        self.assertEqual(code, 1, report)
        self.assertEqual((self.fx.local / "skills/alpha/SKILL.md").read_text(), skill_md("alpha"))
        self.assertIn("updated", (self.fx.local / "skills/beta/SKILL.md").read_text())
        self.assertNotIn("verified", json.loads((self.fx.local / ".skill-lock.json").read_text())["skills"]["alpha"])
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), "")
        self.assertIsNotNone(report["commit"])

    def test_unrelated_staged_file_is_not_committed(self) -> None:
        self.sync_local()
        note = self.fx.local / "unrelated.txt"
        note.write_text("keep staged\n")
        sh(self.fx.local, "git", "add", "unrelated.txt")
        self.fx.upstream_commit({"tdd": {"SKILL.md": skill_md("tdd", "new\n")},
                                 "pr": {"SKILL.md": skill_md("pr")},
                                 "retro": {"SKILL.md": skill_md("retro")}})
        code, report = self.fx.run()
        self.assertEqual(code, 0, report)
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), "A  unrelated.txt\n")
        self.assertNotIn("unrelated.txt", sh(self.fx.local, "git", "show", "--pretty=", "--name-only", "HEAD"))

    def test_git_commit_failure_restores_files_manifest_and_index(self) -> None:
        self.sync_local()
        self.fx.upstream_commit({"tdd": {"SKILL.md": skill_md("tdd", "new\n")},
                                 "pr": {"SKILL.md": skill_md("pr")},
                                 "retro": {"SKILL.md": skill_md("retro")}})
        old_manifest = (self.fx.local / updater.MANIFEST).read_bytes()
        original = updater.git
        def fail_commit(repo, *args, **kwargs):
            if args and args[0] == "commit":
                raise RuntimeError("fixture commit rejection")
            return original(repo, *args, **kwargs)
        with patch.object(updater, "git", fail_commit):
            code, report = self.fx.run()
        self.assertEqual(code, 1, report)
        self.assertIsNone(report["commit"])
        self.assertEqual((self.fx.local / updater.MANIFEST).read_bytes(), old_manifest)
        self.assertEqual(self.fx.read("tdd"), skill_md("tdd", "one\ntwo\nthree\nfour\nfive\n"))
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), "")

    def test_index_restore_failure_is_incomplete_and_stops_later_sources(self) -> None:
        self.sync_local()
        self.fx.upstream_commit({"tdd": {"SKILL.md": skill_md("tdd", "new\n")},
                                 "pr": {"SKILL.md": skill_md("pr")},
                                 "retro": {"SKILL.md": skill_md("retro")}})
        (self.fx.local / ".git/index.lock").write_text("fixture lock\n")
        code, report = self.fx.run()
        self.assertEqual(code, 1, report)
        self.assertTrue(report["rollback_incomplete"])
        self.assertEqual(report["sources"]["matt"]["rollback"], "incomplete")
        self.assertIn("index restore failed", report["sources"]["matt"]["error"])
        self.assertEqual(self.fx.read("tdd"), skill_md("tdd", "one\ntwo\nthree\nfour\nfive\n"))

    def test_check_plugin_failure_is_not_a_successful_exit(self) -> None:
        self.sync_local()
        out = io.StringIO()
        def failure(report, check=False):
            report.needs_human.append("plugin inventory failed")
        with patch.object(updater, "update_plugins", failure), contextlib.redirect_stdout(out):
            code = updater.main(["--repo", str(self.fx.local), "--check", "--plugins"])
        self.assertEqual(code, 1)

    def test_validation_failure_rolls_back_and_allows_retry(self) -> None:
        self.sync_local()
        self.fx.upstream_commit({"tdd": {"SKILL.md": skill_md("tdd", "new\n")},
                                 "pr": {"SKILL.md": skill_md("pr")},
                                 "retro": {"SKILL.md": skill_md("retro")}})
        def invalid(dirs, validator):
            return [(p, False, "fixture invalid") for p in dirs]
        with patch.object(validate_skills, "validate", invalid):
            code, report = self.fx.run()
        self.assertEqual(code, 1, report)
        self.assertEqual(sh(self.fx.local, "git", "status", "--porcelain"), "")
        code, report = self.fx.run()
        self.assertEqual(code, 0, report)


class IntegrityAndPluginTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp(prefix="skills-update-test-"))
        self.addCleanup(shutil.rmtree, root)
        self.root = root

    def test_matching_lock_does_not_hide_corrupt_installed_bytes(self):
        skill = self.root / "skills/example/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("corrupted\n")
        lock = {"skills": {"example": {"sourceUrl": "https://github.com/example/skills.git",
                                         "skillPath": "SKILL.md", "skillFolderHash": "tree"}}}
        (self.root / ".skill-lock.json").write_text(json.dumps(lock))
        import hashlib
        good = b"upstream\n"
        digest = hashlib.sha1(b"blob " + str(len(good)).encode() + b"\0" + good).hexdigest()
        data = {"sha": "tree", "tree": [{"path": "SKILL.md", "type": "blob", "sha": digest}]}
        def official(args, **kwargs):
            out = {"sha": "commit", "commit": {"tree": {"sha": "tree"}}} if "/commits/" in args[-1] else data
            return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
        with patch.object(updater, "run", official):
            with self.assertRaisesRegex(RuntimeError, "installed bytes differ"):
                updater.verify_lock_source(self.root, ["example"])
            skill.write_bytes(good)
            self.assertEqual(updater.verify_lock_source(self.root, ["example"])["verified"], {"example": "tree"})

    def test_checkout_attributes_verify_crlf_without_accepting_content_drift(self):
        upstream = self.root / "upstream"
        upstream.mkdir()
        sh(upstream, "git", "init", "-q")
        sh(upstream, "git", "config", "user.email", "test@example.com")
        sh(upstream, "git", "config", "user.name", "Test")
        (upstream / ".gitattributes").write_text("*.cmd text eol=crlf\n")
        folder = upstream / "package"
        folder.mkdir()
        (folder / "run.cmd").write_bytes(b"@echo off\necho good\n")
        sh(upstream, "git", "add", "-A")
        sh(upstream, "git", "commit", "-qm", "source")
        commit_sha = sh(upstream, "git", "rev-parse", "HEAD").strip()
        tree_sha = sh(upstream, "git", "rev-parse", "HEAD^{tree}").strip()
        folder_sha = sh(upstream, "git", "rev-parse", "HEAD:package").strip()
        blob_sha = sh(upstream, "git", "rev-parse", "HEAD:package/run.cmd").strip()
        installed = self.root / "skills/example/run.cmd"
        installed.parent.mkdir(parents=True)
        installed.write_bytes(b"@echo off\r\necho good\r\n")
        lock = {"skills": {"example": {"sourceUrl": "https://github.com/example/skills.git",
            "skillPath": "package/SKILL.md", "skillFolderHash": folder_sha}}}
        (self.root / ".skill-lock.json").write_text(json.dumps(lock))
        tree = {"sha": tree_sha, "tree": [{"path": "package", "type": "tree", "sha": folder_sha},
                 {"path": "package/run.cmd", "type": "blob", "sha": blob_sha}]}
        real_run = updater.run
        def source_run(args, **kwargs):
            if args[0].endswith("/gh"):
                out = {"sha": commit_sha, "commit": {"tree": {"sha": tree_sha}}} if "/commits/" in args[-1] else tree
                return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
            return real_run([upstream.as_uri() if a == "https://github.com/example/skills.git" else a for a in args], **kwargs)
        with patch.object(updater, "run", source_run):
            updater.verify_lock_source(self.root, ["example"])
            installed.write_bytes(b"@echo off\r\necho corrupt\r\n")
            with self.assertRaisesRegex(RuntimeError, "installed bytes differ"):
                updater.verify_lock_source(self.root, ["example"])

    def test_pinned_commit_verifies_at_its_ref_without_comparing_head(self):
        skill = self.root / "skills/example/SKILL.md"
        skill.parent.mkdir(parents=True)
        data = b"pinned\n"
        skill.write_bytes(data)
        ref = "a" * 40
        lock = {"skills": {"example": {"sourceUrl": "https://github.com/example/skills.git", "ref": ref,
                                         "skillPath": "SKILL.md", "skillFolderHash": ref}}}
        (self.root / ".skill-lock.json").write_text(json.dumps(lock))
        import hashlib
        digest = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        tree = {"sha": "different-tree-sha", "tree": [{"path": "SKILL.md", "type": "blob", "sha": digest}]}
        def official(args, **kwargs):
            out = {"sha": ref, "commit": {"tree": {"sha": "different-tree-sha"}}} if "/commits/" in args[-1] else tree
            return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
        with patch.object(updater, "run", side_effect=official) as call:
            updater.verify_lock_source(self.root, ["example"])
        self.assertIn(ref, call.call_args_list[0].args[0][-1])
        self.assertNotIn("HEAD", call.call_args_list[0].args[0][-1])

    def test_malformed_plugin_inventory_is_reported_without_crashing(self):
        def fake_run(args, **kwargs):
            out = [{"invalid": True}] if args[0] == "claude" else {"installed": []}
            return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
        report = updater.Report()
        with patch.object(updater, "run", fake_run), patch.object(updater.shutil, "which", return_value=None):
            updater.update_plugins(report, check=True)
        self.assertEqual(report.plugins["claude-inventory"]["status"], "failed")
        self.assertTrue(report.needs_human)

    def test_plugin_update_targets_each_project_and_preserves_scope(self):
        project_a = self.root / "project-a"
        project_b = self.root / "project-b"
        project_a.mkdir()
        project_b.mkdir()
        entries = [{"id": "one@official", "scope": "user", "version": "1", "enabled": True,
                    "installPath": "/user/plugins/cache/official/one/1"},
                   {"id": "two@official", "scope": "project", "version": "1", "enabled": True,
                    "installPath": "/user/plugins/cache/official/two/1", "projectPath": str(project_a)},
                   {"id": "two@official", "scope": "project", "version": "1", "enabled": False,
                    "installPath": "/user/plugins/cache/official/two/1", "projectPath": str(project_b)},
                   {"id": "pinned@fixed", "scope": "user", "version": "1", "enabled": False,
                    "installPath": "/user/plugins/cache/fixed/pinned/1"},
                   {"id": "local@local", "scope": "user", "version": "1", "enabled": False,
                    "installPath": "/local", "readFromFolder": "/local"}]
        calls = []
        def fake_run(args, **kwargs):
            calls.append((args, kwargs.get("cwd")))
            if args[:4] == ["claude", "plugin", "marketplace", "list"]:
                out = [{"name": "official", "source": "github"},
                       {"name": "fixed", "source": "github", "ref": "v1"}]
            elif args[:3] == ["claude", "plugin", "list"]:
                out = entries
            elif args[:3] == ["claude", "plugin", "update"]:
                for entry in entries:
                    if entry["id"] == args[3] and (entry["scope"] == "user" or entry.get("projectPath") == str(kwargs["cwd"])):
                        entry["version"] = "2"
                out = {}
            elif args[:3] == ["codex", "plugin", "list"]:
                out = {"installed": []}
            elif args[:4] == ["codex", "plugin", "marketplace", "upgrade"]:
                out = {"selectedMarketplaces": [], "upgradedRoots": [], "errors": []}
            else:
                out = {}
            # Return independent snapshots, as the real CLI does.
            return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
        report = updater.Report()
        with patch.object(updater, "run", fake_run), patch.object(updater.shutil, "which", return_value=None):
            updater.update_plugins(report)
        updates = [(args, cwd) for args, cwd in calls if args[:3] == ["claude", "plugin", "update"]]
        self.assertEqual(updates, [
            (["claude", "plugin", "update", "one@official", "--scope", "user"], Path.home()),
            (["claude", "plugin", "update", "two@official", "--scope", "project"], project_a),
            (["claude", "plugin", "update", "two@official", "--scope", "project"], project_b),
        ])
        for project in (project_a, project_b):
            result = report.plugins[f"claude-plugin:two@official:project:{project}"]
            self.assertEqual(result["status"], "updated")
            self.assertEqual(result["version"], "2")
        self.assertEqual(report.plugins["claude-scope-enabled"]["status"], "verified")
        self.assertEqual(report.plugins["claude-plugin:local@local:user"]["status"], "held")
        self.assertEqual(report.plugins["claude-plugin:pinned@fixed:user"]["status"], "held")
        self.assertEqual(report.needs_human, [])

    def test_only_incoming_codex_home_is_mutated_and_other_homes_are_observed(self):
        import os
        incoming = self.root / "incoming"
        calls = []
        def fake_run(args, **kwargs):
            if args[0] == "codex":
                calls.append((args, kwargs.get("env", {}).get("CODEX_HOME")))
            if args[:3] == ["codex", "plugin", "list"]:
                result = {"installed": []}
            elif args[:4] == ["codex", "plugin", "marketplace", "upgrade"]:
                result = {"errors": [], "selectedMarketplaces": [], "upgradedRoots": []}
            else:
                result = []
            return subprocess.CompletedProcess(args, 0, json.dumps(result), "")
        with patch.dict(os.environ, {"CODEX_HOME": str(incoming)}), patch.object(updater, "run", fake_run), patch.object(updater.shutil, "which", return_value=None):
            updater.update_plugins(updater.Report())
        mutations = [home for args, home in calls if "upgrade" in args]
        self.assertEqual(mutations, [str(incoming.resolve())])
        self.assertIn(str((Path.home() / ".codex").resolve()), [home for args, home in calls if "list" in args])

    def test_missing_project_is_unknown_coverage_and_never_updated_from_home(self):
        project = self.root / "missing-project"
        entries = [{"id": "one@official", "scope": "project", "version": "1", "enabled": False,
                    "installPath": "/user/plugins/cache/official/one/1", "projectPath": str(project)}]
        calls = []
        def fake_run(args, **kwargs):
            calls.append(args)
            if args[:3] == ["claude", "plugin", "list"]:
                out = entries
            elif args[0] == "claude":
                out = [{"name": "official", "source": "github"}]
            elif args[:3] == ["codex", "plugin", "list"]:
                out = {"installed": []}
            else:
                out = {}
            return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
        report = updater.Report()
        with patch.object(updater, "run", fake_run), patch.object(updater.shutil, "which", return_value=None):
            updater.update_plugins(report)
        result = report.plugins[f"claude-plugin:one@official:project:{project}"]
        self.assertEqual(result["status"], "failed")
        self.assertIn("coverage unknown", result["error"])
        self.assertFalse(any(args[:3] == ["claude", "plugin", "update"] for args in calls))

    def test_check_mode_never_updates_or_runs_setup(self):
        calls = []
        def fake_run(args, **kwargs):
            calls.append(args)
            out = [] if args[0] == "claude" else {"installed": []}
            return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
        with patch.object(updater, "run", fake_run), patch.object(updater.shutil, "which", return_value=None):
            updater.update_plugins(updater.Report(), check=True)
        self.assertFalse(any("update" in args or "upgrade" in args or args[0] == "bash" for args in calls))

    def test_manual_wrapper_propagates_updater_failure(self):
        wrapper = Path(__file__).resolve().parents[1] / "claude/bin/update-all.sh"
        if not wrapper.exists():
            self.skipTest("Claude wrapper not installed")
        fake = self.root / "uv"
        fake.write_text("#!/bin/sh\nexit 7\n")
        fake.chmod(0o755)
        import os
        env = os.environ.copy()
        env["PATH"] = str(self.root) + ":" + env["PATH"]
        result = subprocess.run(["bash", str(wrapper)], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 7)
        self.assertNotIn("Update complete", result.stdout)


class ImpeccableAgentTests(unittest.TestCase):
    def test_subagents_land_in_the_repository_when_the_skill_matches_upstream(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="skills-update-test-"))
        self.addCleanup(shutil.rmtree, root)
        fx = Fixture(root)
        for skill in (fx.upstream / ".agents/skills/impeccable", fx.local / "skills/impeccable"):
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(skill_md("impeccable"))
        agent = fx.upstream / ".claude/agents/impeccable-documenter.md"
        agent.parent.mkdir(parents=True)
        agent.write_text("agent\n")
        sh(fx.upstream, "git", "add", "-A")
        sh(fx.upstream, "git", "commit", "-q", "-m", "release")
        config = {
            "repo": fx.upstream.as_uri(),
            "skill": "impeccable",
            "upstream_skill_path": ".agents/skills/impeccable",
            "upstream_agents_path": ".claude/agents",
            "target": "claude/agents",
        }
        report = updater.Report()
        scratch = Path(tempfile.mkdtemp(prefix="skills-update-test-"))
        self.addCleanup(shutil.rmtree, scratch)
        updater.sync_impeccable_agents(fx.local, config, report, scratch)
        self.assertEqual(report.impeccable_agents, {"status": "synced", "copied": ["impeccable-documenter.md"]})
        self.assertEqual((fx.local / "claude/agents/impeccable-documenter.md").read_text(), "agent\n")
        self.assertIn("claude/agents/impeccable-documenter.md", updater.dirty_paths(fx.local))


class LocalGateTests(unittest.TestCase):
    def test_gate_deleted_by_a_lock_update_is_restored(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="skills-update-test-"))
        self.addCleanup(shutil.rmtree, root)
        fx = Fixture(root)
        fx.local_commit({"ai-seo": {"SKILL.md": skill_md("ai-seo"), updater.LOCAL_GATE: GATE}}, "x")
        report = updater.Report()
        def manager_replaces_package(args, **kwargs):
            (fx.local / "skills/ai-seo" / updater.LOCAL_GATE).unlink()
            return subprocess.CompletedProcess(args, 0, "updated", "")
        with patch.object(updater, "AGENTS_REPO", fx.local), patch.object(updater, "run", manager_replaces_package):
            updater.update_lock_skills(fx.local, "skills@fixture", report, ["ai-seo"])
        self.assertEqual(report.gates_restored, ["skills/ai-seo/agents/openai.yaml"])
        self.assertEqual(fx.read("ai-seo", updater.LOCAL_GATE), GATE)


if __name__ == "__main__":
    unittest.main()
