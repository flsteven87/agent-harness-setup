---
name: latest
description: "Pull the remote default branch into local main until they are exactly equal, carrying uncommitted work and preserving local-only commits, then refresh shared MEMORY.md. Use when the user asks to update, pull or bring a repository up to date; catchup handles read-only context recovery."
---

# Latest

Make local main equal the fetched remote tip (same OID, ahead 0 / behind 0) and record the result in
the primary checkout's `MEMORY.md`, so the owner keeps developing on current code.

An invocation authorizes the whole local path: fetch, preserve local-only commits, move main, carry
uncommitted files across the move, resolve the conflicts carrying produces, and return a detached
primary checkout to main. Remotes stay unchanged. A stale memory entry alone does not invoke this
workflow; continue separately requested work after synchronization.

Uncommitted files in the primary checkout are the owner's work in progress, whichever session wrote
them. **Carry** them: their content survives the move, merged onto the new tip, including files the
incoming commits also change. Other branches, worktrees and stashes stay as they are. Git cleanup
belongs to `$git-converge-main` and `$ship`; existing keyed MEMORY entries and a missing `MEMORY.md`
belong to `$handoff`.

## 1. Fetch and inventory

From the active worktree, resolve the primary checkout (first record of
`git worktree list --porcelain`), read the applicable instructions and the `MEMORY.md`
[umbrella](../handoff/SKILL.md#format), then run:

```bash
python3 "$HOME/.agents/skills/git-converge-main/scripts/git_converge.py" audit . --fetch --edge-checks --json
```

Hold its `state_token` as the anchor. A fetch failure leaves local branches untouched: report remote
facts as stale and rerun without `--fetch` for a local inventory. Read each branch through
`local_integration` and `remote_integration` (`reachable`, `patch-equivalent`, `not-proven`,
`unknown`) with `local_proof` and `remote_proof`, its upstream (`tracking`, `gone`, `none`, with
divergence), and its checkout (owning worktree or `unattached`). A gone upstream is metadata, not
integration proof; a patch-equivalent branch is a cleanup candidate, not deletion authority. Rerun
once with `--merge-proof` only when a remote `not-proven` result could change the ranked next action.
Any omitted recovery entry keeps that class Waiting.

Done when you hold the default branch, its fetched OID and the anchor.

## 2. Align main

Run the shared sync script ([behavior and report fields](../ship/references/exact-finalization.md#default-branch-sync))
as a preview, then with `--execute` while the preview still matches the inventory. Concurrent
sessions can move main between the two, so fetch again and take `$fetched_default_oid` from the
remote-tracking ref in the same command as `--execute`:

```bash
python3 "$HOME/.agents/skills/ship/scripts/sync_default_branch.py" \
  --repo "$primary" --default-branch "$default_branch" --target "$fetched_default_oid" --exact [--execute]
```

Act on its `default_branch_sync` report:

- **`fast_forwarded`, `aligned`, `already_current`**: main is at the target. Keep any `preserved_ref`;
  it owns the old local-only commits.
- **`conflicts` listed**: main has moved; each listed file holds conflict markers and `carry_stash`
  holds the original edits. Resolve each file from both intents: independent additions (separate
  rows, sections, functions) keep both sides; a line both sides rewrote takes the incoming version as
  the shipped fact, with the local intent reapplied on top. Then prove the carry: `git diff --check`
  is clean, every local hunk in `carry_stash` is present in the working tree, and only then
  `git stash drop` that exact stash. When the two intents contradict and choosing is a product call,
  leave the markers and stash in place and bring that one decision to the owner.
- **`blocked`**: main is unchanged; `detail` names an ignored file the move would overwrite, a
  preservation-ref collision, a Git operation in progress, or a target older than the tracked remote
  (fetch and rerun with the new tip). Keep any created preservation ref and
  record the exact path, ref or operation as the next action.

Done when `git rev-parse "$default_branch"` equals the fetched OID, no file holds conflict markers and
this run's carry stash is dropped; or one exact blocker is named.

### Checkout

A task-branch caller keeps its branch and HEAD. When the primary checkout is detached and main is
unattached, switch it after alignment with `git switch --no-overwrite-ignore "$default_branch"` and
verify the symbolic branch and HEAD, so Orca and Git both show main. An active native-lane custody
requirement, Git operation, or main owned by another worktree keeps the checkout as it is; report
main alignment and the checkout blocker separately. Secondary detached checkouts, services and
running apps stay as they are.

## 3. Refresh the checkpoint

Rerun the audit without fetch, with the same `--edge-checks` and `--merge-proof` settings. This
post-action inventory anchors the checkpoint; the expected move changes HEAD, branch relations and
reflogs. Report any other drift.

Immediately before editing, re-read the umbrella and each entry you will change, and edit by hunk.
Replace `## Current State` with repository-wide facts: the synchronization result with both OIDs,
any carried files and preserved refs, compact attention counts and shared blockers, current branch,
HEAD, worktree count, and the inventory token. Unresolved risks that are not yet owned work stay
there as facts.

- **Owned work outside any entry** (an item with an owner and a next action, such as a finding that
  waits on the owner's confirmation), wherever it sits outside a `###` entry: in Current State,
  before the first entry of a workstream section, or in any section the
  [handoff format](../handoff/SKILL.md#format) does not define. It becomes a new keyed entry in its
  class section, under a fresh key.
- **Every other item outside an entry** moves to the format section that owns it: rules every session
  honors to `## Standing Context` (keep each moved group's title as a `####` heading), pointers to
  `## Durable Pointers`, custody obligations to `## Retained Context`; a finished or obsolete item is
  dropped once Git or its evidence owner holds it. Remove a section this leaves empty.
- **Existing entries stay byte for byte.** Check each entry's routing line, opening the entry
  only when its line names evidence to check. For each entry that live evidence contradicts (a
  worktree, merge, ticket state, or environment fact), or whose outcome looks complete, add
  `- Stale: <key> — <what the evidence shows>` to Current State. The board marks that card, and the
  entry's owner corrects it: its receiver, its next `$handoff`, or an explicit cleanup.

Verify only evidence needed for those lines. Remaining acceptance or custody facts keep a minimal
owner, pointer and next action or removal condition. When `MEMORY.md` is absent, report `NO_MEMORY`;
synchronization still counts. Rerun the same audit without fetch after writing: its token may differ
only because `MEMORY.md` changed; report any other difference as concurrent drift with both readings.

## Done

Report exact alignment only when local main equals the fetched remote OID with ahead 0 / behind 0;
otherwise report incomplete with the exact blocker and next executable action. State before/after
OIDs, whether main fast-forwarded, aligned after preservation, or was already equal; each preserved
ref with its old OID; each carried file and how its conflicts were resolved; and the caller's actual
branch/HEAD. A checkout blocker remains visible even when main aligned. File-content equality alone
does not prove commit equality. Every worktree, local branch, dirty path, stash and Git operation is
accounted for, and every changed memory claim traces to the final inventory. Call the repository
clean only when the inventory covered every worktree and found no dirty, unique, active, or retained
survivor; cleanliness is separate from synchronization.
