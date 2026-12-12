# Agent Harness Setup

One checkout supplies Claude Code, Codex and their shared engineering skills.
Edit the shared policy in `PROFILE.md`, Claude files in `claude/` and Codex defaults in `codex/`.

The repository includes task-completion contracts (`skills/endgame`), milestone delivery
(`skills/milestone-dispatch`), review, shipping and session continuity, together with host setup
scripts. Skill instructions describe a workflow; actual permissions and repository delivery
policy remain authoritative.

## Where to look

- `PROFILE.md` is the working contract both runtimes load: authority, stop conditions,
  verification and delegation.
- `scripts/update_external_skills.py` updates each external skill source on its own and restores
  a failed source to its entry bytes. `scripts/validate_skills.py` validates skill folders.
- `skills/endgame/scripts/stop_gate.py` and `references/line_break_gate.py` are Stop hooks. The
  first keeps a session working while contracted work is open; the second blocks a stop after a
  UI text edit that has no line-break verdict.
- `codex/rules/default.rules` holds the command safety rules for Codex.
- `skills/consult` gets a read-only second opinion from the other provider on a frozen artifact.
- `skills/session-insights` normalizes Claude Code and Codex transcripts into a local SQLite
  warehouse and reports recurring failures.
- `skills/ship`, `skills/handoff`, `skills/catchup` and `skills/milestone-dispatch` cover delivery
  and session continuity.

## Setup

This setup targets macOS with Git, GitHub CLI, jq, uv, Python 3.11+, npx, trash, Claude Code
and Codex. Sign in to the CLIs first. The Codex account must list stable Astra 6.3 or
newer and Luna 6 or newer. Review [Claude settings](claude/settings.json),
[automatic command hooks](claude/hooks), [Codex defaults](codex/config.base.toml) and
[project instructions](AGENTS.md) before installing. Claude uses auto mode and Codex
uses full filesystem access. Only install a revision you trust.

On a new host, inspect the planned changes before applying them. The first check returns
1 for missing files. Resolve any conflicts before running the installer.

```sh
git clone --recurse-submodules https://github.com/flsteven87/agent-harness-setup.git ~/.agents
cd ~/.agents
uv run --no-project --with tomlkit python scripts/bootstrap.py --check
uv run --no-project --with tomlkit python scripts/bootstrap.py
uv run --no-project --with tomlkit python scripts/bootstrap.py --check
```

Bootstrap links shared skills and Claude files individually. It copies the Claude settings
template only when the runtime has no settings and installs its enabled plugins for that
template. Existing settings remain host-owned. Review template changes manually if customized.
Codex receives copies of roles and rules and a merge of shared configuration keys. The GitHub
wrapper uses the caller's authentication. No separate Claude repository is needed.

### Moving from separate checkouts

Close active sessions first. Preserve both old checkouts, including ignored files and local
changes, in private backups outside the new tree. Leave the old remotes with their backups.
Install into an empty `~/.agents` and a non-Git `~/.claude` directory. Restore credentials,
session state and local settings directly to their runtime homes. Review conflicting links
and customized files individually. Never copy a runtime directory or private Git history
into this checkout. To roll back, restore the original directories and Codex configuration
from the backups. The installer refuses an existing Git checkout at `~/.claude`.

### Maintenance

Pull with `git pull --ff-only`, inspect changes and rerun bootstrap. Run
`bash ~/.claude/setup.sh` to refresh only Claude links. Use `~/.claude/bin/update-all.sh --check`
to inspect external skills and plugins. A renamed skill with a sibling alias is linked once.
If bootstrap reports an obsolete link under `~/.claude/skills`, inspect its target with
`readlink`. Move only the obsolete link to Trash and rerun bootstrap. Keep the target intact.

The optional `--commit` mode commits verified updates
locally. Review them before publishing.

Codex engineering uses the newest stable Astra at medium effort, exploration uses low and
research uses the newest stable Luna at max. Milestone dispatch selects Astra at launch.
Run `bash ~/.claude/automations/daily-dev-update/run.sh` to refresh just the installed model
defaults and roles, or schedule that command locally. No scheduler is installed.
Add `--include-orca` to bootstrap or the refresh command only to opt into managing all
local Orca Codex accounts, including their ChatGPT login mode and reasoning effort.
Native Codex uses the shared service tier. Orca keeps its own speed selection per account.
The direct API allowlist is separate from subscription worker selection. If catalogs
disagree or only older models are available, refresh the affected CLI catalogs first.

## Local operating information

Company host instructions, account routing, project audits, archives, credentials and session
state belong outside the shared tracked tree. Personal research, `private/` and MEMORY.md are
ignored. Use neutral examples in shared instructions and test fixtures. Keep private host settings
in the runtime's local configuration rather than adding them to this repository.

## External packages

External skills and the Owl submodule retain their upstream provenance. See `.skill-lock.json`,
`external-skills.json` and `.gitmodules`; update through their existing source-management route.
Third-party licenses and notices remain attached to their respective packages.

The imported Claude Code files retain their [MIT license](claude/LICENSE).
Existing third-party materials keep their own licenses.
