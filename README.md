# Agent Harness Setup

Shared skills and configuration for a Claude Code / Codex engineering workflow.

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

Read `AGENTS.md` before installing. The expected location is `~/.agents`:

```sh
gh repo clone flsteven87/agent-harness-setup ~/.agents -- --recurse-submodules
uv run --no-project --with tomlkit python ~/.agents/scripts/bootstrap.py
```

Bootstrap also installs the separately maintained `claude-code-setup` companion configuration.
Review both configurations before running it. Authentication, required command-line tools and
host-specific integrations are configured on each host; copying configuration does not sign in.
The gh wrapper uses the caller's current authentication and contains no organization/account map.

## Local operating information

Company host instructions, account routing, project audits, archives, credentials and session
state belong outside the shared tracked tree. Personal research, `private/` and MEMORY.md are
ignored. Use neutral examples in shared instructions and test fixtures. Keep private host settings
in the runtime's local configuration rather than adding them to this repository.

## External packages

External skills and the Owl submodule retain their upstream provenance. See `.skill-lock.json`,
`external-skills.json` and `.gitmodules`; update through their existing source-management route.
Third-party licenses and notices remain attached to their respective packages.
