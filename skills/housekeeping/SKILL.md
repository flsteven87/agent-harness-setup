---
name: housekeeping
description: Clean one repository's agent-facing context end to end — instruction files, repo skills, shared and auto memory, spent plans and reviews, superseded docs, and regenerable local clutter. Use for housekeeping, 整理 or 清理 a repository, or stale agent artifacts piling up.
---

# Housekeeping

Leave one repository's agent-facing context **lean**: every document that remains is current, has
one job, and is reachable from a pointer; everything spent is gone. The next agent should read less
and trust what it reads.

An invocation is a cleanup across every surface below and authorizes the whole pass through its
finish line. When the request asks only to audit, review, list or recommend (盤點, 看看, 建議), stop
after Judge and report the findings instead.

## Surfaces

| Surface | In scope | Owner elsewhere |
|---|---|---|
| Instruction files | `AGENTS.md`, `CLAUDE.md`, nested and tool-specific variants | User-level files → `$setup-hygiene` |
| Repo skills and agent config | `.agents/skills`, `.claude/{skills,commands,agents}`, `.codex`, `.cursor/rules` | Runtime-installed plugin skills |
| Memory | Repo `MEMORY.md`, handoff folders, the runtime's auto-memory for this project (`~/.claude/projects/<encoded path>/memory/`) | — |
| Plans, specs, reviews, reports, research, archives | Anything under `docs/` or elsewhere that records a point in time | Live contracts that code or runbooks cite |
| Local clutter | Regenerable untracked or ignored files: logs, empty dirs, tool output, stale build info | Dependency and build dirs the toolchain owns |

Product source, tests, migrations, lockfiles, env and secret files stay outside the pass. Branches,
stashes, worktrees, remote refs and unreachable objects belong to `$git-converge-main`: name them
in the report as a referral.

## 1. Inventory

```bash
bash ~/.agents/skills/housekeeping/scripts/scan.sh [--project /path/to/repo]
```

The scan lists each surface with tracking state, age, inbound references (tracked files that name
it), open markers, status lines, dead links in instruction files, memory section sizes and local
clutter. Read every flagged file before judging it; the counts point, they do not decide.

Done when every row of the scan has a verdict from step 2.

## 2. Judge

Give each item one verdict: **keep**, **update**, **merge** (into a named owner), **delete**, or
**owner decision**. The rules below decide; they follow from one test: does this content change a
future action, and is this the one place it lives?

**Plans and designs.** A plan is spent once Git shows its work shipped. Find the symbol, route or
flag it introduced with `git log -S '<symbol>'`; unchecked boxes in a shipped plan are bookkeeping
nobody did, not open work. Zero hits means unbuilt: keep the design, retire only its step list.
Partially built: keep it and note what remains. A spent plan is deleted outright; Git already
keeps history, so an `archive/` folder of spent plans is itself a delete candidate. A plan that
code, SQL or a runbook cites as the current contract stays.

**Point-in-time reviews, audits, reports, research.** Spent once every open finding has a current
owner: a memory entry, a ticket, or the document the instruction files point at. Carry each
unowned finding into its owner first, then delete. A report the instructions or runbook name as
the current page stays.

**One owner per topic.** When two documents cover one topic, keep the one that pointers name, merge
any unique facts into it, repoint links, and delete the other.

**Instruction files.** Keep durable rules and the reasons behind them. Remove **caches** of the
environment (directory trees, file and page counts, dependency versions, table lists): the
repository answers those and the copies go stale. Fix or drop dead links. When `CLAUDE.md` and
`AGENTS.md` overlap, `AGENTS.md` owns shared rules and `CLAUDE.md` keeps `@AGENTS.md` plus
Claude-only lines. Move a repeatable procedure into a skill. Rewrite with `$writing-for-agents`.

**Skills and agent config.** One job per skill. A vendored copy of an external skill is refreshed
from its upstream, or deleted when the runtime already installs that upstream. A command, agent or
skill folder that an installed skill supersedes is deleted; one with no successor and no evident
use goes to the owner.

**Memory.** Apply the [handoff retention rule](../handoff/SKILL.md#retention) across the whole
file: remove completed entries, move each entry to the section that matches its state, merge
entries that wait on the same decision, resolve contradictions toward the newest owner decision,
and fold each `Stale:` line into its entry by correcting the entry against current evidence.
In auto-memory, the index holds one line per memory; drop state snapshots the shared `MEMORY.md`
owns, delete memories that current evidence contradicts, and update ones that drifted. Memory
files have no Git history, so edit by hunk and carry every unique decision and custody fact.

**Local clutter.** Regenerable files (logs, empty dirs, tool screenshots, stale build info) are
deleted with `trash`. Untracked content that only a person could recreate (owner documents,
designs, proposals) is kept and listed.

**Owner decision** is reserved for a product, legal or business call that evidence cannot settle,
and for tooling whose use only the owner knows; everything else gets a verdict from the rules
above. Collect these into one batch for the report and continue with the rest.

Done when every scanned item has a verdict and every delete or merge names its evidence.

## 3. Execute

Apply verdicts class by class. Before deleting or moving a tracked document, `git grep` its name
and update every reference in the same change. Create no backup copies: Git holds tracked history,
`trash` holds local files. Preserve unrelated dirty paths.

Done when no reference points at a removed path (`git grep` for each removed name returns only
intended hits) and each merged topic has one current owner.

## 4. Land

Commit exactly the tracked housekeeping paths as one task-scoped commit and continue to the
repository's finish line through `$ship`. Untracked memory edits are complete once written.

## Report

List every changed or deleted path grouped by verdict, each kept item that needs an owner decision
with its question, untracked owner content left in place, and referrals to `$git-converge-main` or
`$setup-hygiene`. For a read-only request the same list is the deliverable, with nothing changed.
