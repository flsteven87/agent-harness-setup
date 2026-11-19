#!/usr/bin/env python3
"""Update installed external skills through their source owners.

Each source is preflighted, updated, validated and verified separately. A failed source is
restored to its entry bytes; each successful source lands in an exact-path chore(skills) commit.
Local workflow replacements are named in external-skills.json, outside upstream ownership.
Without --commit this command checks the inventory without updating installed files.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import hashlib
import os
import re
import signal
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse, quote

import validate_skills

AGENTS_REPO = Path.home() / ".agents"
MANIFEST = "external-skills.json"
OWNED_PATHS = ("skills", "claude/agents", ".skill-lock.json", MANIFEST)
LOCAL_GATE = "agents/openai.yaml"


@dataclass
class Report:
    lock_updated: list[str] = field(default_factory=list)
    gates_restored: list[str] = field(default_factory=list)
    matt: dict = field(default_factory=dict)
    impeccable_agents: dict = field(default_factory=dict)
    invalid: list[str] = field(default_factory=list)
    needs_human: list[str] = field(default_factory=list)
    commit: str | None = None
    sources: dict = field(default_factory=dict)
    local_owned: dict = field(default_factory=dict)
    plugins: dict = field(default_factory=dict)
    commits: list[str] = field(default_factory=list)
    cleanup_pending: list[str] = field(default_factory=list)
    rollback_incomplete: bool = False


class RollbackIncomplete(RuntimeError):
    """Entry bytes could not be restored; keep the recovery backup."""


def run(args: list[str], cwd: Path | None = None, check: bool = True, env: dict | None = None, text: bool = True) -> subprocess.CompletedProcess:
    process = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=text, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=180)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
        raise RuntimeError(f"bounded timeout: {args[0]}") from None
    result = subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
    if check and result.returncode:
        raise RuntimeError(f"{args[0]} exited {result.returncode}: {stderr.strip()[-1200:]}")
    return result


def git(repo: Path, *args: str, check: bool = True) -> str:
    return run(["git", "-C", str(repo), *args], check=check).stdout


def dirty_paths(repo: Path, paths=OWNED_PATHS) -> list[str]:
    if not paths:
        return []
    out = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *paths)
    entries = iter(out.split("\0"))
    changed = []
    for entry in entries:
        if not entry:
            continue
        changed.append(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:
            changed.append(next(entries))
    return changed


# --- lock-managed skills ---------------------------------------------------------------------


def update_lock_skills(repo: Path, cli: str, report: Report, names: list[str]) -> None:
    repo = repo.resolve()
    if repo != AGENTS_REPO.resolve():
        raise RuntimeError("global skills CLI only supports the actual ~/.agents owner; use --skip-lock in fixtures")
    if os.environ.get("XDG_STATE_HOME"):
        raise RuntimeError("XDG_STATE_HOME selects a different skills lock; resolve its owner before updating")
    gates = {name: (repo / "skills" / name / LOCAL_GATE).read_bytes() for name in names
             if (repo / "skills" / name / LOCAL_GATE).is_file()}
    result = run(["npx", "-y", cli, "update", *names, "-g", "-y"], cwd=Path.home())
    # The pinned CLI can report per-skill failures while its process exits successfully.
    if re.search(r"(?:Failed to update|failed to check|failed to fetch|could not check)",
                 result.stdout + result.stderr, re.IGNORECASE):
        raise RuntimeError("skills CLI reported an incomplete update; source restored")
    for name, data in gates.items():
        path = repo / "skills" / name / LOCAL_GATE
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            report.gates_restored.append(str(path.relative_to(repo)))


def verify_lock_source(repo: Path, names: list[str]) -> dict:
    entries = json.loads((repo / ".skill-lock.json").read_text())["skills"]
    first = entries[names[0]]
    url = urlparse(first["sourceUrl"])
    if url.scheme != "https" or url.netloc != "github.com":
        raise RuntimeError("source has no supported official GitHub verification route")
    source = url.path.strip("/").removesuffix(".git")
    gh = str(Path.home() / ".local/bin/gh")
    selected = json.loads(run([gh, "api", f"repos/{source}/commits/{quote(first.get('ref') or 'HEAD', safe='')}"]).stdout)
    root_tree = selected["commit"]["tree"]["sha"]
    tree = json.loads(run([gh, "api", f"repos/{source}/git/trees/{root_tree}?recursive=1"]).stdout)
    if tree["sha"] != root_tree:
        raise RuntimeError("official tree response does not identify the selected commit tree")
    if tree.get("truncated"):
        raise RuntimeError("official source tree is truncated; coverage unknown")
    by_path = {item["path"]: item for item in tree["tree"]}
    def installed_file(path):
        parts = Path(path).parts
        return (parts[-1] not in {"metadata.json", ".DS_Store"}
                and not set(parts[:-1]) & {".git", "__pycache__", "__pypackages__"})
    verified = {}
    for name in names:
        entry = entries[name]
        prefix = str(Path(entry["skillPath"]).parent)
        prefix = "" if prefix == "." else prefix + "/"
        expected = tree["sha"] if not prefix else by_path[prefix.rstrip("/")]["sha"]
        if entry["skillFolderHash"] != expected and not (not prefix and entry["skillFolderHash"] == selected["sha"]):
            raise RuntimeError(f"{name}: lock does not match the fresh upstream folder; no current verdict")
        wanted = {path[len(prefix):]: item["sha"] for path, item in by_path.items()
                  if path.startswith(prefix) and item["type"] == "blob"
                  and path[len(prefix):] != LOCAL_GATE and installed_file(path[len(prefix):])}
        local = local_files(repo / "skills" / name)
        actual = {path: hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
                  for path, data in local.items() if path != LOCAL_GATE and installed_file(path)}
        if actual != wanted and any(b"\r\n" in data for data in local.values()):
            # Git checkout applies upstream attributes (e.g. *.cmd text eol=crlf).
            # Verify the exact checkout at the same measured tree, never ignore a byte mismatch.
            with tempfile.TemporaryDirectory(prefix="skill-checkout-verification-") as scratch:
                checkout = Path(scratch) / "source"
                run(["git", "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse",
                     first["sourceUrl"], str(checkout)])
                if git(checkout, "rev-parse", "HEAD").strip() != selected["sha"]:
                    run(["git", "-C", str(checkout), "fetch", "--quiet", "--depth", "1", "origin", selected["sha"]])
                    run(["git", "-C", str(checkout), "checkout", "--quiet", "FETCH_HEAD"])
                if git(checkout, "rev-parse", "HEAD^{tree}").strip() != tree["sha"]:
                    raise RuntimeError("source moved during checkout verification; no current verdict")
                if prefix:
                    run(["git", "-C", str(checkout), "sparse-checkout", "set", prefix.rstrip("/")])
                else:
                    run(["git", "-C", str(checkout), "sparse-checkout", "disable"])
                checked_out = local_files(checkout / prefix)
                wanted = {path: hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
                          for path, data in checked_out.items() if path != LOCAL_GATE and installed_file(path)}
        if actual != wanted:
            missing = sorted(wanted.keys() - actual.keys())
            extra = sorted(actual.keys() - wanted.keys())
            changed = sorted(path for path in actual.keys() & wanted.keys() if actual[path] != wanted[path])
            raise RuntimeError(f"{name}: installed bytes differ from upstream; missing={missing}, extra={extra}, changed={changed}")
        verified[name] = expected
    return {"upstream_commit": selected["sha"], "upstream_tree": tree["sha"], "verified": verified}


# --- Matt Pocock skills ----------------------------------------------------------------------


class Upstream:
    """A blobless clone read through git plumbing, so no checkout is needed."""

    def __init__(self, url: str, workdir: Path):
        self.path = workdir / "upstream"
        run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", url, str(self.path)])
        self.head = git(self.path, "rev-parse", "HEAD").strip()

    def manifest(self, rev: str) -> dict[str, str]:
        plugin = json.loads(git(self.path, "show", f"{rev}:.claude-plugin/plugin.json"))
        entries = plugin["skills"]
        if not isinstance(entries, list) or any(not isinstance(entry, str) for entry in entries):
            raise ValueError("upstream skills manifest must contain a list of paths")
        result = {}
        for entry in entries:
            path = Path(entry)
            if path.is_absolute() or ".." in path.parts or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", path.name):
                raise ValueError(f"invalid upstream skill path: {entry}")
            if path.name in result:
                raise ValueError(f"duplicate upstream skill name: {path.name}")
            result[path.name] = path.as_posix().removeprefix("./")
        return result

    def files(self, rev: str, path: str) -> dict[str, bytes]:
        names = git(self.path, "ls-tree", "-r", "--name-only", rev, "--", path).splitlines()
        return {
            name.removeprefix(path + "/"): run(["git", "-C", str(self.path), "show", f"{rev}:{name}"], text=False).stdout
            for name in names
        }


def local_files(skill_dir: Path) -> dict[str, bytes]:
    if not skill_dir.is_dir():
        return {}
    return {
        path.relative_to(skill_dir).as_posix(): path.read_bytes()
        for path in sorted(skill_dir.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def write(skill_dir: Path, rel: str, data: bytes | None) -> None:
    target = skill_dir / rel
    if data is None:
        if target.exists():
            run(["trash", str(target)])
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def sync_skill(skill_dir: Path, old: dict[str, bytes], new: dict[str, bytes]) -> tuple[str, list[str]]:
    """Preflight the whole package before publishing upstream-owned bytes."""
    local = local_files(skill_dir)
    conflicts = [rel for rel in sorted(old.keys() | new.keys() | local.keys())
                 if rel != LOCAL_GATE and local.get(rel) not in (old.get(rel), new.get(rel))]
    if conflicts:
        return "conflict", conflicts
    changed = False
    for rel in sorted(old.keys() | new.keys()):
        if rel == LOCAL_GATE or local.get(rel) == new.get(rel):
            continue
        write(skill_dir, rel, new.get(rel))
        changed = True
    return ("updated" if changed else "unchanged"), []


def codex_gate(skill_md: bytes) -> bytes:
    frontmatter = skill_md.decode("utf-8").split("---", 2)[1]
    implicit = "disable-model-invocation: true" not in frontmatter
    return f"policy:\n  allow_implicit_invocation: {'true' if implicit else 'false'}\n".encode()


def sync_matt(repo: Path, config: dict, report: Report, upstream: Upstream) -> None:
    old_rev, new_rev = config["commit"], upstream.head
    status = {"old": old_rev, "new": new_rev, "updated": [], "added": [], "removed": []}
    report.matt = status
    excluded = set(config.get("exclude", {}))
    old_manifest = {k: v for k, v in upstream.manifest(old_rev).items() if k not in excluded}
    new_manifest = {k: v for k, v in upstream.manifest(new_rev).items() if k not in excluded}
    conflicted = False
    for name in sorted(old_manifest.keys() | new_manifest.keys()):
        skill_dir = repo / "skills" / name
        old = upstream.files(old_rev, old_manifest[name]) if name in old_manifest else {}
        new = upstream.files(new_rev, new_manifest[name]) if name in new_manifest else {}
        if name not in old_manifest:
            if skill_dir.exists():
                report.needs_human.append(f"matt: new upstream skill {name} collides with an existing folder")
                conflicted = True
                continue
            for rel, data in new.items():
                write(skill_dir, rel, data)
            if LOCAL_GATE not in new and "SKILL.md" in new:
                write(skill_dir, LOCAL_GATE, codex_gate(new["SKILL.md"]))
            status["added"].append(name)
            continue
        if name not in new_manifest:
            local = local_files(skill_dir)
            if all(local.get(rel) == data for rel, data in old.items()):
                run(["trash", str(skill_dir)])
                status["removed"].append(name)
            else:
                report.needs_human.append(f"matt: upstream removed {name}, which has local changes")
                conflicted = True
            continue
        outcome, files = sync_skill(skill_dir, old, new)
        if outcome == "conflict":
            report.needs_human.append(f"matt: {name} conflicts in {', '.join(files)}")
            conflicted = True
        elif outcome != "unchanged":
            status[outcome].append(name)
    if not conflicted:
        config["commit"] = new_rev
        status["verified"] = sorted(new_manifest)


# --- Impeccable Claude subagents ---------------------------------------------------------------


def sync_impeccable_agents(repo: Path, config: dict, report: Report, workdir: Path) -> None:
    clone = workdir / "impeccable"
    run(["git", "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse", config["repo"], str(clone)])
    run(["git", "-C", str(clone), "sparse-checkout", "set", config["upstream_skill_path"], config["upstream_agents_path"]])
    installed = repo / "skills" / config["skill"]
    upstream_files = local_files(clone / config["upstream_skill_path"])
    installed_files = local_files(installed)
    upstream_files.pop(LOCAL_GATE, None)
    installed_files.pop(LOCAL_GATE, None)
    if upstream_files != installed_files:
        report.impeccable_agents = {"status": "skipped"}
        report.needs_human.append("impeccable: installed skill differs from upstream HEAD; subagents not synced")
        return
    target = repo / config["target"]
    copied = []
    for source in sorted((clone / config["upstream_agents_path"]).glob("*.md")):
        destination = target / source.name
        if not destination.is_file() or destination.read_bytes() != source.read_bytes():
            target.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            copied.append(source.name)
    report.impeccable_agents = {"status": "synced", "copied": copied}


# --- run -------------------------------------------------------------------------------------


def scope_state(repo: Path, paths: list[str]) -> dict[str, str]:
    state = {}
    for rel in paths:
        root = repo / rel
        if root.is_symlink():
            raise RuntimeError(f"source scope is a symlink: {rel}")
        files = root.rglob("*") if root.is_dir() else [root]
        for path in files:
            if path.is_symlink():
                raise RuntimeError(f"source package contains a symlink: {path.relative_to(repo)}")
            if path.is_file() and "__pycache__" not in path.parts:
                state[str(path.relative_to(repo))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return state


def update_plugins(report: Report, check: bool = False) -> None:
    """Use only official, scoped interfaces; native/App/local ownership stays intact."""
    def attempt(key, action):
        try:
            report.plugins[key] = action()
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, StopIteration) as error:
            report.plugins[key] = {"status": "failed", "error": str(error)}
            report.needs_human.append(f"{key}: {error}")

    try:
        markets = json.loads(run(["claude", "plugin", "marketplace", "list", "--json"], cwd=Path.home()).stdout)
        before = json.loads(run(["claude", "plugin", "list", "--json"], cwd=Path.home()).stdout)
        if not isinstance(markets, list) or not isinstance(before, list):
            raise ValueError("official Claude plugin inventory is not a list")
        for market in markets:
            if not isinstance(market, dict) or not isinstance(market.get("name"), str):
                raise ValueError("official Claude marketplace has no valid name")
        for plugin in before:
            if not isinstance(plugin, dict) or any(not isinstance(plugin.get(key), str) for key in ("id", "scope", "version")):
                raise ValueError("official Claude plugin has invalid id/scope/version")
    except (RuntimeError, OSError, ValueError) as error:
        report.plugins["claude-inventory"] = {"status": "failed", "error": str(error)}
        report.needs_human.append(f"claude-inventory: {error}")
        markets, before = [], None
    for market in markets:
        key = "claude-market:" + market["name"]
        held = (market.get("ref") not in (None, "", "main", "master", "HEAD")
                or market.get("source") == "directory")
        def refresh(market=market, held=held):
            if not check and not held:
                run(["claude", "plugin", "marketplace", "update", market["name"]], cwd=Path.home())
            return {"status": "held" if held else "refreshed" if not check else "unmeasured",
                    "reason": "fixed ref/local directory owner" if held else "marketplace refresh does not prove installed plugin update"}
        attempt(key, refresh)
    for plugin in before or []:
        key = "claude-plugin:" + plugin["id"] + ":" + plugin["scope"]
        project = plugin.get("projectPath")
        if project:
            key += ":" + project
        eligible = (plugin["scope"] in {"user", "project", "local"} and not plugin.get("readFromFolder")
                    and "/plugins/cache/" in plugin.get("installPath", ""))
        market_name = plugin["id"].rsplit("@", 1)[-1]
        market = next((m for m in markets if m["name"] == market_name), {})
        fixed = (market.get("ref") not in (None, "", "main", "master", "HEAD")
                 or market.get("source") == "directory")
        if plugin["scope"] == "user" and fixed:
            eligible = False
        if not eligible or check:
            report.plugins[key] = {"status": "held" if not eligible else "unmeasured", "version": plugin["version"],
                                   "reason": ("explicit source ref/local directory owner; report its necessity and removal condition"
                                              if fixed else "session/synced/App/local owner") if not eligible else "check-only"}
            continue
        def upgrade(plugin=plugin):
            cwd = Path.home()
            if plugin["scope"] != "user":
                project = plugin.get("projectPath")
                if not project or not Path(project).is_absolute() or not Path(project).is_dir():
                    raise RuntimeError("project/local plugin target is unavailable; coverage unknown")
                cwd = Path(project)
                contextual = json.loads(run(["claude", "plugin", "marketplace", "list", "--json"], cwd=cwd).stdout)
                selected = next(m for m in contextual if m["name"] == plugin["id"].rsplit("@", 1)[-1])
                if (selected.get("ref") not in (None, "", "main", "master", "HEAD")
                        or selected.get("source") == "directory"):
                    return {"status": "held", "version": plugin["version"],
                            "reason": "project source ref/local owner; report its necessity and removal condition"}
                run(["claude", "plugin", "marketplace", "update", selected["name"]], cwd=cwd)
            run(["claude", "plugin", "update", plugin["id"], "--scope", plugin["scope"]], cwd=cwd)
            after = json.loads(run(["claude", "plugin", "list", "--json"], cwd=Path.home()).stdout)
            found = next(p for p in after if p["id"] == plugin["id"] and p["scope"] == plugin["scope"]
                         and p.get("projectPath") == plugin.get("projectPath"))
            return {"status": "updated" if found["version"] != plugin["version"] else "current",
                    "before": plugin["version"], "version": found["version"]}
        attempt(key, upgrade)
    if before is not None:
        def enabled_state():
            after = json.loads(run(["claude", "plugin", "list", "--json"], cwd=Path.home()).stdout)
            tuples = lambda entries: sorted((p["id"], p["scope"], p.get("projectPath", ""), p.get("enabled")) for p in entries)
            if tuples(before) != tuples(after):
                raise RuntimeError("scope/enabled inventory changed; inspect exact official plugin state before further updates")
            return {"status": "verified", "entries": len(after)}
        attempt("claude-scope-enabled", enabled_state)
    if not check:
        def links():
            run(["bash", str(Path.home() / ".claude/setup.sh")], cwd=Path.home())
            return {"status": "verified", "owner": "~/.claude/setup.sh"}
        attempt("claude-skill-links", links)
    effective = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if not effective.is_absolute():
        report.plugins["codex-home"] = {"status": "failed", "error": "CODEX_HOME must name an absolute runtime home"}
        report.needs_human.append("codex-home: resolve the incoming absolute runtime home")
        return
    effective = effective.resolve()
    homes = {"effective": effective}
    default = (Path.home() / ".codex").resolve()
    if default != effective:
        homes["default"] = default
    visible = shutil.which("codex")
    if visible:
        binary = Path(visible).resolve()
        if len(binary.parents) > 5 and binary.parent.name == "bin" and binary.parents[2].name == "releases" and binary.parents[3].name == "standalone":
            owner = binary.parents[5]
            if (owner / "packages/standalone/current/bin/codex").resolve() == binary:
                if owner.resolve() not in homes.values():
                    homes["owner"] = owner.resolve()
    for role, home in homes.items():
        def codex_marketplaces(role=role, home=home):
            env = os.environ.copy()
            env["CODEX_HOME"] = str(home)
            listing = json.loads(run(["codex", "plugin", "list", "--json"], cwd=Path.home(), env=env).stdout)
            result = {"selectedMarketplaces": [], "upgradedRoots": [], "errors": []}
            if not check and home == effective:
                result = json.loads(run(["codex", "plugin", "marketplace", "upgrade", "--json"], cwd=Path.home(), env=env).stdout)
            if result.get("errors"):
                raise RuntimeError("official marketplace upgrade reported errors: " + str(result["errors"]))
            after = json.loads(run(["codex", "plugin", "list", "--json"], cwd=Path.home(), env=env).stdout)
            tuples = lambda data: sorted((p["pluginId"], p.get("enabled")) for p in data["installed"])
            if tuples(listing) != tuples(after):
                raise RuntimeError("Codex installed/enabled inventory changed")
            return {"status": "refreshed" if result.get("upgradedRoots") else "held", "home": str(home).replace(str(Path.home()), "~"),
                    "entries": len(after["installed"]), "git_targets": len(result.get("selectedMarketplaces", [])),
                    "reason": "inventory only outside the incoming home" if home != effective else "App/runtime/curated/local versions remain managed by their owner"}
        attempt("codex-marketplaces:" + role, codex_marketplaces)


@contextlib.contextmanager
def transaction(repo: Path, paths: list[str], report: Report):
    """Restore only this source's scope when update or validation fails."""
    scratch = Path(tempfile.mkdtemp(prefix="external-skill-transaction-"))
    clean = False
    snapshot_complete = False
    try:
        for rel in paths:
            source, backup = repo / rel, scratch / rel
            if source.is_symlink():
                raise RuntimeError(f"source scope is a symlink: {rel}")
            if source.is_dir():
                shutil.copytree(source, backup, symlinks=True)
            elif source.is_file():
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, backup)
        snapshot_complete = True
        try:
            yield
        except BaseException:
            try:
                for rel in paths:
                    live, backup = repo / rel, scratch / rel
                    if live.exists() or live.is_symlink():
                        run(["trash", str(live)])
                    if backup.is_dir():
                        shutil.copytree(backup, live, symlinks=True)
                    elif backup.is_file():
                        live.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(backup, live)
            except BaseException as error:
                raise RollbackIncomplete(f"rollback incomplete; preserve backup {scratch}: {error}") from error
            clean = True
            raise
        clean = True
    finally:
        if clean or not snapshot_complete:
            try:
                shutil.rmtree(scratch)
            except OSError:
                report.cleanup_pending.append(str(scratch))


def commit(repo: Path, report: Report, paths: list[str]) -> None:
    changed = dirty_paths(repo, paths)
    if not changed:
        return
    # --only excludes unrelated staged changes from the commit and preserves their index state.
    git(repo, "add", "-A", "--", *changed)
    git(repo, "commit", "--only", "-q", "-m", "chore(skills): update verified external sources", "--", *changed)
    report.commit = git(repo, "rev-parse", "HEAD").strip()
    report.commits.append(report.commit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=AGENTS_REPO)
    parser.add_argument("--commit", action="store_true", help="update and commit verified sources")
    parser.add_argument("--check", action="store_true", help="inspect ownership without modifying installed skills")
    parser.add_argument("--plugins", action="store_true", help="also refresh supported user/project plugins in the effective Claude and Codex homes")
    parser.add_argument("--skip-lock", action="store_true", help="skip the global skills CLI")
    args = parser.parse_args(argv)
    if args.check and args.commit:
        parser.error("choose --check or --commit")
    repo = args.repo.resolve()
    manifest_path = repo / MANIFEST
    manifest = json.loads(manifest_path.read_text())
    report = Report(local_owned=manifest["matt"].get("exclude", {}))
    if args.check or not args.commit:
        lock = json.loads((repo / ".skill-lock.json").read_text()) if (repo / ".skill-lock.json").exists() else {"skills": {}}
        if args.plugins:
            update_plugins(report, check=True)
        print(json.dumps({"mode": "check", "matt": manifest["matt"], "lock_managed": sorted(lock["skills"]),
                          "dirty": dirty_paths(repo), "plugins": report.plugins, "upstream_freshness": "not measured; run --commit to update and verify"}, indent=2))
        return 1 if report.needs_human else 2 if dirty_paths(repo) else 0
    if dirty := dirty_paths(repo, [MANIFEST]):
        print(json.dumps({"error": "uncommitted source ownership manifest", "paths": dirty}, indent=2))
        return 2
    lock_path = Path(git(repo, "rev-parse", "--git-path", "external-skills.lock").strip())
    if not lock_path.is_absolute():
        lock_path = repo / lock_path
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"error": "another external-skills updater owns this repository"}))
            return 2
        with tempfile.TemporaryDirectory(prefix="external-skills-") as scratch:
            workdir = Path(scratch)
            entry_dirty = dirty_paths(repo)

            def source(name, paths, update, verify=None):
                dirty = [p for p in entry_dirty if any(p == rel or p.startswith(rel.rstrip("/") + "/") for rel in paths)]
                if dirty:
                    report.sources[name] = {"status": "blocked", "paths": dirty, "retry": "resolve these owned edits, then rerun"}
                    report.needs_human.append(f"{name}: uncommitted source-owned paths: {', '.join(dirty)}")
                    return False
                before = copy.deepcopy(manifest)
                try:
                    with transaction(repo, sorted(set(paths + [MANIFEST])), report):
                        before_files = scope_state(repo, paths)
                        start = len(report.needs_human)
                        update()
                        if len(report.needs_human) != start:
                            raise RuntimeError("; ".join(report.needs_human[start:]))
                        after_files = scope_state(repo, paths)
                        changed = sorted(p for p in before_files.keys() | after_files.keys() if before_files.get(p) != after_files.get(p))
                        dirs = [repo / "skills" / n for n in sorted({Path(p).parts[1] for p in changed if p.startswith("skills/")})
                                if (repo / "skills" / n / "SKILL.md").is_file()]
                        if dirs:
                            if not validate_skills.DEFAULT_VALIDATOR.is_file():
                                raise RuntimeError("skill-creator validator missing")
                            invalid = [f"{p.name}: {message}" for p, valid, message in validate_skills.validate(dirs, validate_skills.DEFAULT_VALIDATOR) if not valid]
                            if invalid:
                                report.invalid.extend(invalid)
                                raise RuntimeError("invalid skill: " + "; ".join(invalid))
                        evidence = verify() if verify else {}
                        if manifest != before:
                            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
                        prior_commit = report.commit
                        commit(repo, report, paths + [MANIFEST])
                        report.sources[name] = {"status": "updated" if changed or manifest != before else "current", "changed": changed,
                                                "commit": report.commit if report.commit != prior_commit else None, **evidence}
                    return True
                except (RuntimeError, OSError, KeyError, ValueError) as error:
                    # This source entered with no staged paths. Restore only its index entries.
                    index_error = ""
                    try:
                        restored = run(["git", "-C", str(repo), "restore", "--staged", "--", *paths, MANIFEST], check=False)
                        if restored.returncode:
                            index_error = f"; index restore failed with exit {restored.returncode}"
                    except (RuntimeError, OSError) as restore_error:
                        index_error = f"; index restore failed: {restore_error}"
                    manifest.clear()
                    manifest.update(before)
                    message = f"{name}: {error}{index_error}"
                    if message not in report.needs_human:
                        report.needs_human.append(message)
                    report.rollback_incomplete = isinstance(error, RollbackIncomplete) or bool(index_error)
                    report.sources[name] = {"status": "failed", "error": str(error) + index_error, "rollback": "incomplete" if report.rollback_incomplete else "completed", "retry": "correct the named source condition, then rerun"}
                    return False

            if not args.skip_lock:
                lock = json.loads((repo / ".skill-lock.json").read_text())
                groups = {}
                for name, entry in lock["skills"].items():
                    groups.setdefault((entry["sourceUrl"], entry.get("ref", "")), []).append(name)
                for (url, ref), names in groups.items():
                    if report.rollback_incomplete:
                        break
                    paths = ["skills/" + name for name in names] + [".skill-lock.json"]
                    pinned = bool(ref and ref not in {"main", "master", "HEAD"})
                    key = "skills:" + url + ("@" + ref if pinned else "")
                    success = source(key, paths,
                           (lambda: None) if pinned else lambda names=names: update_lock_skills(repo, manifest["skills_cli"], report, names),
                           lambda names=names: verify_lock_source(repo, names))
                    if success and pinned:
                        report.sources[key].update(status="held", reason="explicit source ref", ref=ref)
                report.lock_updated = [Path(p).parts[1] for name, result in report.sources.items() if name.startswith("skills:") and result["status"] == "updated" for p in result["changed"] if p.startswith("skills/")]
                report.lock_updated = sorted(set(report.lock_updated))

            try:
                if report.rollback_incomplete:
                    raise RuntimeError("stopped after incomplete rollback; preserve the named backup")
                upstream = Upstream(manifest["matt"]["repo"], workdir)
                config = manifest["matt"]
                names = set(upstream.manifest(config["commit"])) | set(upstream.manifest(upstream.head))
                paths = ["skills/" + name for name in sorted(names - set(report.local_owned))]
                source("matt", paths, lambda: sync_matt(repo, config, report, upstream))
            except (RuntimeError, OSError, ValueError) as error:
                report.sources["matt"] = {"status": "failed", "error": str(error), "rollback": "not needed; discovery did not publish files"}
                report.needs_human.append(f"matt: {error}")
            if "impeccable_claude_agents" in manifest and not report.rollback_incomplete:
                config = manifest["impeccable_claude_agents"]
                source("impeccable-agents", [config["target"]], lambda: sync_impeccable_agents(repo, config, report, workdir))

    if args.plugins and not report.rollback_incomplete:
        update_plugins(report)
    print(json.dumps(report.__dict__, indent=2))
    return 1 if report.needs_human or report.cleanup_pending else 0


if __name__ == "__main__":
    sys.exit(main())
