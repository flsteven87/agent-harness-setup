# Agent Skill Workspace

Treat installed user skills as one current setup, not a compatibility surface. Keep
repository-owned runtime `SKILL.md` files focused on execution and validate every changed one with
`scripts/validate_skills.py` (the `skill-creator` validator, accepting Claude Code frontmatter)
plus its affected script tests.

External skills update only through `scripts/update_external_skills.py --commit`. Each source
owns one update transaction: preflight its paths, update through its manager, validate installed
bytes against current upstream metadata, then commit exactly that source's paths. A failed source
restores its entry files and leaves a structured retry condition; other sources continue. Local
workflow replacements are named with reasons in `external-skills.json` → `matt.exclude`; their
files are repository-owned and do not receive upstream merges. Add or remove an external skill
through its source manager and commit exactly its lock entry and changed folders. Gate external
skills in runtime configuration (Claude `skillOverrides`, Codex `[[skills.config]]`); the updater
preserves the local `agents/openai.yaml` metadata file.

`--check` is read-only and labels unmeasured upstream freshness explicitly. `--plugins` adds
supported native marketplace and user/project/local plugin refreshes in their exact project contexts,
and verifies scope/enabled preservation in measured runtime homes. `~/.claude/bin/update-all.sh`
delegates here, propagates failures and does
not update general CLIs/runtimes. App/runtime/curated plugins and pinned local sources keep their
existing installation owner.

## Shared Profile

Native plugins are pinned in `plugins/lock.json`. Before installing, updating, enabling, or
removing pstack, read `references/pstack-plugin.md` for the shared source and runtime boundaries.

`PROFILE.md` is the user-level profile both runtimes load: `~/.claude/CLAUDE.md` imports it and
`~/.codex/AGENTS.md` links to it. Keep behavior shared there unless a runtime truly differs. A
Claude-only line goes in `claude/CLAUDE.md`; a Codex-only line goes in the profile's `## In Codex`.

## Host Setup

A new host clones this repository with
`git clone --recurse-submodules https://github.com/flsteven87/agent-harness-setup.git ~/.agents` and runs
`uv run --no-project --with tomlkit python ~/.agents/scripts/bootstrap.py`, which links the bundled
Claude files into a runtime directory outside Git. Use `--check` to inspect drift.
Keep Claude source in `claude/` and local overrides in the runtime home. Bootstrap seeds
`~/.claude/settings.json` only when missing. `codex/` holds the Codex
settings every host shares (rules and agents copied, `config.base.toml` merged into the host's
`config.toml`); a host-only Codex setting stays in that host's `~/.codex`. `claude/agents` holds
Impeccable's Claude subagents, which the updater refreshes and `~/.claude/setup.sh` links. `bin/gh`
is the account-neutral wrapper bootstrap links into `~/.local/bin`.

Owl is the one submodule. In an existing checkout, initialize it from the repository root with
`git submodule update --init -- vendor/owl-designer-skills`. If Owl is still unavailable, stop
instead of substituting improvised Owl guidance.

## Setup Optimization Boundary

Optimize repository-owned instructions, skills, routing, memory, scripts, and artifacts. System and
plugin skills, `vendor/`, `.skill-lock.json` entries, upstream-managed copies, and units of uncertain
ownership are external; preserve their contents.

Read external source as evidence. External recommendations and changes require the user's explicit
scope: either named units or whole-package selection. When whole-package selection is authorized,
evaluate retention or reversible disablement through the source manager or runtime configuration;
do not patch, wrap, or fork the package. Preserve unique work and apply the user's deletion rules
before uninstalling. Without that scope, resolve conflicts in owned routing and report anything
that remains unresolved.

## Agent Design

`$agents-best-practices` owns agent, prompt, tool, context, and harness design and audits.
Use the unchanged upstream package in `skills/agents-best-practices`. For a scoped prompt or skill
edit, check representative affected requests; scale the work to the change. For an existing
system, use its current owners and the focused audit or troubleshooting mode. Project authority
and approved autonomy determine action gates; generic examples do not add approval steps. Load
only the references needed for the task.

