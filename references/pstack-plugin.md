# pstack native plugin

## Ownership and historical port state

The owner selected the complete pstack package on 2026-10-23, with activation to be
decided capability by capability. On 2026-10-23 the owner approved starting with Encode
Lessons in Structure and Attack the Premise, emphasizing the former. Agentpack was
rejected. Keep the upstream package unchanged.

`plugins/lock.json` owns the source commit and version. Both native marketplace
managers use that immutable local checkout. This lock is a record, not an automatic
installer. `plugins/pstack-models.md` owns the shared settings sheet, linked from each
runtime home. Existing bootstrap does not install this plugin on a new host.

Historical observation (2026-10-23): `0.9.102`, commit
`356c6e0f978df729eb16f227d795f34d221c5aad`, ID `pstack@pstack-claude`.
The shared source is under
`~/.local/share/agent-plugins/pstack/356c6e0f978df729eb16f227d795f34d221c5aad`.
Do not change that checkout in place while sessions use it.

## Selected principles

`~/.agents/PROFILE.md` owns the shared triggers for both runtimes; `codebase-design`
also routes interface work to Minimize Reader Load.
When a trigger fires, read `~/.agents/plugins/lock.json`, expand its `pstack.checkout`, append
`pstack.package_path`, and read the matching file below completely, including its
frontmatter. Resolve paths from that package root, not the current project directory.

| Selected principle | Upstream file relative to the package root |
| --- | --- |
| Encode Lessons in Structure | `skills/principle-encode-lessons-in-structure/SKILL.md` |
| Attack the Premise | `skills/principle-attack-the-premise/SKILL.md` |
| Laziness Protocol | `skills/principle-laziness-protocol/SKILL.md` |
| Minimize Reader Load | `skills/principle-minimize-reader-load/SKILL.md` |

These are selected reference reads, not plugin activation. Read only the matched
principle; consult its relative references only when the current task needs them.
Keep the existing workflow owner and profile authority. Loading a reference does not
activate poteto-mode, its playbooks, other plugin skills, or a broader change scope.
If the pinned source or selected file is missing, report that unavailable reference
and continue under the existing workflow; do not substitute a different version.

For structural lessons, apply an in-scope correction at its existing owner. When
judgment is unavoidable, sharpen that owner's instruction and example. A lesson
outside the authorized task is a named follow-up, not permission to modify another
system. Retire a redundant reminder only when the structural enforcement covers it;
retain authority and confirmation rules.

On package updates, review changes to these files and any references they use before
adopting the new pin. Additional upstream principles do not join this selection
automatically. This routing is agent-followed guidance, not a runtime security gate.

### Replacement decisions — 2026-10-24

The owner requested replacement rather than accumulating duplicate principles.
Laziness Protocol replaces the profile's generic smallest-shape instruction.
Minimize Reader Load replaces its layer/state/abstraction justification clause and
codebase-design's three interface-size questions and speculative-adapter rule.
The latter skill retains its module vocabulary, deletion test, and test-seam guidance:
they describe interface ownership and testability beyond the selected principle.
Operational controls for agents/retries/fallbacks, explicit compatibility requirements,
scope, authority, and the end-state objective remain profile-owned. A smaller diff
does not justify leaving the requested outcome incomplete or removing a required seam.
Subtraction and domain-modeling principles remain unselected; no package files change.

Validation used fresh subscription sessions on 2026-10-24: Codex `gpt-6-astra`
and Claude `claude-opus-5-5[1m]`. Both received the same ordinary design-advice request,
without principle names or instructions to demonstrate routing: adding CSV to a
single-caller JSON CLI, retaining an SDK-isolating PaymentGateway with an error
contract and failure-injection seam, and keeping a typo fix separate from a template
rewrite. The first trigger wording covered changes but missed advice: both answered
well without reading the leaves. After explicitly including design advice, both
traces show the two pinned leaf reads, and both reject the speculative framework,
retain the useful payment boundary, and keep the typo scope narrow. This is a bounded
routing/behavior check, not a measured improvement over baseline or a long-term
compliance rate. The changed codebase-design skill passed the repository validator;
all default and Orca profile import chains still reach the shared profile.

## Runtime boundaries

The exact plugin ID is disabled in every installed home. The shared sheet additionally
sets `session hook: off`. Hook suppression alone does not prevent skill selection.
Enabling the package exposes its skill inventory; it does not mean manual invocation
only or that all workflows have been approved.

- Codex: `[plugins."pstack@pstack-claude"]` with `enabled = false` in the selected
  `CODEX_HOME/config.toml`. Preserve the caller's home and ChatGPT login configuration.
- Claude: `enabledPlugins["pstack@pstack-claude"] = false` in the selected config
  directory's `settings.json`. Keep unrelated settings unchanged.
- Link each home's `pstack-models.md` to `~/.agents/plugins/pstack-models.md`.
- Start a fresh conversation after changing activation. Existing conversation text
  is not erased by disabling a plugin.

Do not treat Claude `skillOverrides` as plugin-skill filtering. Per-skill controls and
project/session activation require a focused runtime test before adoption. In particular,
the Codex `-c 'plugins."pstack@pstack-claude".enabled=true'` experiment did not change
the `skills/list` inventory in 0.163.0; do not advertise it as a verified session gate.

## Install and update

Resolve the intended runtime home before every native command. Orca has independent
Codex account homes and Claude profile settings. Do not replace the incoming home
with the default home. For default Claude, leave `CLAUDE_CONFIG_DIR` unset.

1. Review upstream changes, choose a full commit, clone with `--recurse-submodules`
   into a new SHA-specific directory, then check out that commit detached.
2. For each Codex home, run `codex plugin marketplace add <checkout> --json`, then
   `codex plugin add pstack@pstack-claude --json`. **Installation enables it:** restore
   the exact plugin ID's `enabled = false` immediately, before starting sessions.
3. For each Claude profile, register with
   `claude plugin marketplace add <checkout> --json`. Install with
   `claude plugin install pstack@pstack-claude --scope user --json` if absent;
   disable with `claude plugin disable pstack@pstack-claude --scope user --json`.
   `already_in_goal_state` is successful disablement. Current Orca profiles share
   `~/.claude/plugins`, but have separate settings: verify each profile.
4. Create the shared settings symlink in every home. Verify native inventories, exact
   source SHA, package bytes and disabled state before recording the new lock.
5. Keep the old source until no sessions reference it. Rollback uses its pinned
   source through the same native managers. Do not use an automatic moving-branch
   update or alter the global plugin default.

Runtime-managed plugin configuration stays outside `codex/config.base.toml`.
Claude's local `settings.json` has skip-worktree set; preserve that existing policy.
This procedure does not manage credentials, history, or unrelated plugins.

## Observed verification — 2026-10-23

- Selected-principle routing: fresh subscription sessions of Codex `gpt-6.1-sol`
  and Claude Code `claude-opus-5-5` read both pinned leaf files and correctly mapped
  recurring config-validation corrections to structural enforcement, two failed fixes
  to a premise check, and a one-off typo to neither trigger. Tool traces confirm the
  reads. Claude's normal-mode run quoted the already-loaded triggers without reading
  any profile file first. An earlier restricted-mode run could resolve the files but
  did not autoload the profile, so it was not accepted as activation evidence.
- All three Codex homes resolve `AGENTS.md` to the shared profile. Default Claude
  imports it; both Orca Claude profiles import that default `CLAUDE.md`. The live
  tests used the active Orca home for each runtime; other homes were checked through
  their import/symlink chains. Fresh sessions are the verified activation boundary.
  These routing probes establish instruction loading, not long-term compliance rates.
- Codex 0.163.0: default home and both existing Orca account homes report installed
  `0.9.102`, disabled. Each cache matches all 262 package files from the pinned source.
  `forced_login_method = "chatgpt"` is retained.
- Claude Code 2.1.309: default home and both existing Orca profile homes report the
  same version, disabled, loading from the pinned directory.
- Codex fresh stdio app-server discovery: disabled inventory contains no pstack
  skills. An isolated temporary home with enabled config discovers all 65 pstack skill
  entries with no skill errors. Test processes were terminated
  and the temporary home removed. No model inference was used.
- Claude workflow execution, Codex session override behavior, selective skill gates,
  hooks during an enabled conversation, and complete E2E workflows remain unverified.

Research evidence: [cross-runtime investigation](../research/pstack-cross-runtime-plugin-management-2026-10-23.md)
and [agentpack evaluation](../research/agentpack-adoption-evaluation-2026-10-23.md).
