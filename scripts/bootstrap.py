#!/usr/bin/env python3
"""Give this host the shared agent setup: Claude Code, Codex, and the tools they call.

Run after cloning this repository to ~/.agents:

    git clone --recurse-submodules https://github.com/flsteven87/agent-harness-setup.git ~/.agents
    uv run --no-project --with tomlkit python ~/.agents/scripts/bootstrap.py

Each step is idempotent and never overwrites a file it does not own:

1. Owl, the one submodule, is initialised.
2. Claude reads files from claude/ and shared skills through links. Its mutable settings
   stay in the runtime home. Plugins come from the bundled settings template.
3. Codex reads the shared profile through a link, and gets copies of the shared rules and agents
   (Codex does not apply a rules file reached through a symlink). A copy is refreshed only while it
   matches a committed version or differs from its template only by the managed model. The
   keys in codex/config.base.toml are merged into ~/.codex/config.toml, leaving the keys Codex owns.
4. ~/.local/bin gets the gh account wrapper.

A path that already holds different content is reported as a conflict and left alone; a file with
identical content becomes the link. ``--check`` reports drift without writing. The exit code is 0
when the host matches, 1 when anything drifts or conflicts, 2 when a prerequisite is missing.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import tomlkit

from codex_models import catalog, latest

HOME = Path.home()
AGENTS = HOME / ".agents"
CLAUDE = HOME / ".claude"
CODEX = HOME / ".codex"
REQUIRED_TOOLS = ("git", "uv", "npx", "claude", "codex", "trash", "jq")


@dataclass
class Report:
    check: bool
    done: list[str] = field(default_factory=list)
    drift: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    def change(self, message: str) -> bool:
        """Record a needed change; return True when this run may perform it."""
        (self.drift if self.check else self.done).append(message)
        return not self.check


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def links() -> dict[Path, Path]:
    return {
        CODEX / "AGENTS.md": AGENTS / "PROFILE.md",
        HOME / ".local/bin/gh": AGENTS / "bin/gh",
    }


def copies() -> dict[Path, Path]:
    pairs = {CODEX / "rules/default.rules": AGENTS / "codex/rules/default.rules"}
    for agent in sorted((AGENTS / "codex/agents").glob("*.toml")):
        pairs[CODEX / "agents" / agent.name] = agent
    return pairs


def committed_blobs(source: Path) -> set[str]:
    rel = source.relative_to(AGENTS).as_posix()
    revs = run(["git", "-C", str(AGENTS), "rev-list", "HEAD", "--", rel]).stdout.split()
    blobs = (run(["git", "-C", str(AGENTS), "rev-parse", f"{rev}:{rel}"]).stdout.strip() for rev in revs)
    return {blob for blob in blobs if blob}


def ensure_copy(path: Path, source: Path, report: Report, model: str | None = None) -> None:
    wanted = source.read_bytes()
    if model:
        template = tomlkit.parse(wanted.decode())
        template["model"] = model
        wanted = tomlkit.dumps(template).encode()
    label = str(path).replace(str(HOME), "~")
    if path.is_file() and not path.is_symlink() and path.read_bytes() == wanted:
        return
    if path.is_symlink() or not path.exists():
        pass
    else:
        installed = path.read_bytes()
        if model:
            # Only the resolved model may differ from a managed role template.
            role = tomlkit.parse(installed.decode())
            role["model"] = model
            installed = tomlkit.dumps(role).encode()
        if installed != wanted and run(["git", "hash-object", str(path)]).stdout.strip() not in committed_blobs(source):
            report.conflicts.append(f"{label} has host edits; fold them into {source}, then rerun")
            return
    if not report.change(f"copy {source} -> {label}"):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.bootstrap-copy")
    temporary.write_bytes(wanted)
    os.replace(temporary, path)


def ensure_link(path: Path, target: Path, report: Report) -> None:
    label = str(path).replace(str(HOME), "~")
    if path.is_symlink() and path.resolve() == target.resolve():
        return
    if path.is_symlink() or (path.exists() and not path.is_file()):
        report.conflicts.append(f"{label} points elsewhere; expected a link to {target}")
        return
    if path.exists() and (not target.is_file() or path.read_bytes() != target.read_bytes()):
        report.conflicts.append(f"{label} differs from {target}; merge it by hand, then rerun")
        return
    if not report.change(f"link {label} -> {target}"):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.bootstrap-link")
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(os.path.relpath(target, path.parent))
    os.replace(temporary, path)


# --- Codex config ----------------------------------------------------------------------------


def base_config() -> tomlkit.TOMLDocument:
    text = (AGENTS / "codex/config.base.toml").read_text(encoding="utf-8")
    return tomlkit.parse(text.replace("{HOME}", str(HOME)))


def merge_table(live, base, prefix: str, report: Report) -> None:
    for key, value in base.items():
        name = f"{prefix}{key}"
        if key == "skills" and "config" in value:
            merge_skill_gates(live, value["config"], report)
            continue
        if isinstance(value, dict):
            if key not in live:
                if report.change(f"config: add [{name}]"):
                    live[key] = tomlkit.table()
                else:
                    continue
            merge_table(live[key], value, f"{name}.", report)
        elif live.get(key) != value:
            if report.change(f"config: set {name} = {json.dumps(value)}"):
                live[key] = value


def merge_skill_gates(live, base_entries, report: Report) -> None:
    """The base owns every [[skills.config]] entry for a shared skill under ~/.agents/skills."""
    shared = str(AGENTS / "skills") + "/"
    wanted = {entry["path"]: dict(entry) for entry in base_entries}
    current = live.get("skills", {}).get("config", [])
    kept = [entry for entry in current if not str(entry.get("path", "")).startswith(shared)]
    present = {entry["path"]: dict(entry) for entry in current if str(entry.get("path", "")).startswith(shared)}
    if present == wanted:
        return
    if not report.change(f"config: set {len(wanted)} shared [[skills.config]] gates"):
        return
    skills = live.setdefault("skills", tomlkit.table())
    entries = tomlkit.aot()
    for entry in [*kept, *wanted.values()]:
        table = tomlkit.table()
        table.update(entry)
        entries.append(table)
    skills["config"] = entries


def sync_codex_config(report: Report, *, home: Path | None = None,
                      model: str | None = None, models_only: bool = False) -> None:
    path = (home or CODEX) / "config.toml"
    live = tomlkit.parse(path.read_text(encoding="utf-8")) if path.exists() else tomlkit.document()
    before = tomlkit.dumps(live)
    base = base_config()
    if model:
        base["model"] = model
    if models_only:
        base = {key: base[key] for key in ("model", "model_reasoning_effort", "service_tier", "forced_login_method")}
        if home is not None and home != CODEX:
            # Orca persists the active account's speed selection independently.
            base.pop("service_tier")
    merge_table(live, base, f"{path}: " if models_only else "", report)
    after = tomlkit.dumps(live)
    if report.check or after == before:
        return
    if path.exists():
        shutil.copyfile(path, path.with_name("config.toml.before-bootstrap"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as handle:
        handle.write(after)
    os.replace(handle.name, path)


def sync_models(report: Report, *, models_only: bool, include_orca: bool = False) -> None:
    """Resolve before writing. Orca's account copies share the native role files."""
    accounts = HOME / "Library/Application Support/orca/codex-accounts"
    homes = [CODEX]
    if include_orca:
        homes.extend(p.parent for p in accounts.glob("*/home/config.toml"))
    versions = {}
    for home in homes:
        rows = catalog(home=home, cwd=HOME)
        versions[home] = (latest(rows, "astra", account=home), latest(rows, "luna"))
    if len(set(versions.values())) != 1:
        raise RuntimeError("Codex catalogs disagree on Astra or Luna. Refresh before syncing shared roles.")
    astra, luna = versions[CODEX]
    for path, source in copies().items():
        role = {"explorer": astra, "researcher": luna}.get(source.stem)
        if role or not models_only:
            ensure_copy(path, source, report, role)
    if report.conflicts:
        return
    for home in homes:
        sync_codex_config(report, home=home, model=astra, models_only=models_only or home != CODEX)


# --- Claude Code -----------------------------------------------------------------------------


def claude_links() -> dict[Path, Path]:
    root = AGENTS / "claude"
    pairs = {CLAUDE / name: root / name for name in ("CLAUDE.md", "statusline-command.sh", "setup.sh")}
    for pattern in ("agents/*.md", "bin/update-all.sh", "commands/*.md", "hooks/*.sh", "hooks/*.py",
                    "output-styles/*.md", "rules/*.md", "references/*.md", "scripts/*.py",
                    "automations/daily-dev-update/run.sh"):
        for source in root.glob(pattern):
            if source.is_file():
                pairs[CLAUDE / source.relative_to(root)] = source
    skip = (AGENTS / "skills/.claude-skip").read_text().splitlines()
    skills = AGENTS / "skills"
    for entry in skills.glob("*/SKILL.md"):
        folder = entry.parent
        # A manager may leave the old name as an alias of a renamed sibling.
        if folder.is_symlink() and folder.resolve().parent == skills.resolve():
            continue
        if folder.name not in skip:
            pairs[CLAUDE / "skills" / folder.name] = folder
    return pairs


def sync_claude(report: Report, *, links_only: bool = False) -> None:
    if (CLAUDE / ".git").exists() or CLAUDE.resolve().is_relative_to(AGENTS.resolve()):
        report.conflicts.append("Keep ~/.claude outside Git. Follow README migration before installing.")
        return
    settings = CLAUDE / "settings.json"
    template = AGENTS / "claude/settings.json"
    if settings.is_symlink() or (settings.exists() and not settings.is_file()):
        report.conflicts.append("Use a regular local file for ~/.claude/settings.json")
        return
    pairs = claude_links()
    # Flag only links back to this checkout. Runtime and plugin skills have other owners.
    for path in (CLAUDE / "skills").glob("*"):
        if path.is_symlink() and path not in pairs and path.resolve().parent == (AGENTS / "skills").resolve():
            report.conflicts.append(f"Obsolete shared skill link: {path}. Review and remove the link, then rerun.")
    # Catch conflicts before installing hooks or changing any existing files.
    preview = report if report.check else Report(check=True)
    for path, source in pairs.items():
        if path.parent.resolve().is_relative_to(AGENTS.resolve()):
            preview.conflicts.append(f"Runtime parent points into the source tree: {path.parent}")
        elif not source.exists():
            preview.conflicts.append(f"Missing source: {source}")
        else:
            ensure_link(path, source, preview)
    if not report.check:
        report.conflicts.extend(preview.conflicts)
    if report.conflicts:
        return
    if not report.check:
        for path, source in pairs.items():
            ensure_link(path, source, report)
    if links_only or report.conflicts:
        return
    # Claude writes runtime state here. Never link that state back into a public checkout.
    if not settings.exists():
        if report.change("seed ~/.claude/settings.json"):
            settings.parent.mkdir(parents=True, exist_ok=True)
            with settings.open("xb") as output:
                output.write(template.read_bytes())
    if settings.is_file() and settings.read_bytes() == template.read_bytes():
        install_claude_plugins(report)


def install_claude_plugins(report: Report) -> None:
    settings = json.loads((CLAUDE / "settings.json").read_text(encoding="utf-8"))
    for name, source in settings.get("extraKnownMarketplaces", {}).items():
        repo = source.get("source", {}).get("repo")
        if repo and not (CLAUDE / "plugins/marketplaces" / name).exists():
            if report.check:
                report.drift.append(f"missing Claude marketplace {name}")
                continue
            result = run(["claude", "plugin", "marketplace", "add", repo])
            (report.done if result.returncode == 0 else report.conflicts).append(f"claude marketplace {name}")
    installed = CLAUDE / "plugins/installed_plugins.json"
    have = set(json.loads(installed.read_text())["plugins"]) if installed.exists() else set()
    for plugin, enabled in settings.get("enabledPlugins", {}).items():
        if enabled and plugin not in have:
            if report.check:
                report.drift.append(f"missing Claude plugin {plugin}")
                continue
            result = run(["claude", "plugin", "install", plugin])
            (report.done if result.returncode == 0 else report.conflicts).append(f"claude plugin {plugin}")


# --- run -------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Give this host the shared agent setup.")
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--claude-links", action="store_true", help="refresh Claude links only")
    modes.add_argument("--models-only", action="store_true", help="refresh Codex defaults and managed roles only")
    parser.add_argument("--include-orca", action="store_true", help="also manage Orca account models and ChatGPT login mode")
    args = parser.parse_args(argv)
    report = Report(check=args.check)

    if AGENTS.resolve() != Path(__file__).resolve().parents[1]:
        parser.error("Install this checkout at ~/.agents first. See README for migration.")
    if args.claude_links:
        sync_claude(report, links_only=True)
    elif not args.models_only:
        missing = [tool for tool in REQUIRED_TOOLS if shutil.which(tool) is None]
        if shutil.which("gh") is None:
            missing.append("gh")
        if missing:
            print(json.dumps({"missing_tools": missing}, indent=2))
            return 2

        owl = AGENTS / "vendor/owl-designer-skills"
        if not any(owl.iterdir() if owl.is_dir() else []) and report.change("init vendor/owl-designer-skills"):
            result = run(["git", "-C", str(AGENTS), "submodule", "update", "--init", "--", "vendor/owl-designer-skills"])
            if result.returncode:
                report.conflicts.append(result.stderr.strip())
                print(json.dumps(report.__dict__, indent=2))
                return 1
        sync_claude(report)
        if not report.conflicts:
            for path, target in links().items():
                ensure_link(path, target, report)
    if not args.claude_links and not report.conflicts:
        try:
            sync_models(report, models_only=args.models_only, include_orca=args.include_orca)
        except RuntimeError as exc:
            report.conflicts.append(str(exc))

    print(json.dumps(report.__dict__, indent=2, ensure_ascii=False))
    return 1 if report.drift or report.conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
