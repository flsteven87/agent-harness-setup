# Separate PRs, Shared CI

Read when CI congestion affects dispatch or the user asks to test multiple PRs together. Keep each
milestone's isolated writer, commit history, PR, review, and full receiver delivery ownership.
Sharing expensive tests is a repository CI capability, not a reason to combine PR ownership.

## Establish the available route

Inspect current workflow triggers, required checks, queue configuration, access/plan availability,
and the repository's delivery contract. Distinguish these mechanisms:

- Concurrent PR checks still run a suite per PR; more runners change waiting time, not duplicated work.
- GitHub's native merge queue verifies candidates containing preceding queued changes. Its merge
  limits control merges, not combined CI builds, and it may add checks beyond those on each PR.
  This tests combined PR changes but does not itself guarantee one full build for the whole batch.
- A batching queue can test several PRs in one combined candidate. To save full-suite runs, the
  repository must also route appropriate checks to that candidate instead of duplicating the full
  suite on every original PR. Keep each PR's required review and prescribed local checks.

Source contracts: [GitHub merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue),
[Mergify batching example](https://docs.mergify.com/merge-queue/batches/).
Discover what the repository actually uses; these references do not select a vendor or authorize
installation, payment, branch-protection changes, or pipeline changes.

## Use an existing batch contract

Carry the repository's supported admission and custody route into each receiver assignment. Each
receiver prepares and reviews its own PR, admits it when ready, and resumes from the durable queue
receipt. The queue owns candidate formation, validation, and merge ordering. Receivers retain exact
ticket reconciliation, delivery observation or authorized staging custody, main synchronization,
checkpoint, and their own source cleanup under `$ship`.

Before treating shared CI as a satisfied gate, require the repository's evidence to identify:

- The current base and ordered PR/head SHAs included in the batch, plus the tested candidate identity.
- Required checks/reviews and their results for that candidate, and the resulting merge identities.
- The queue's owner and recovery handle, including handling of changed heads/bases, conflicts, batch
  failures, and any split/retest. A changed candidate needs its applicable checks again.
- How the tested candidate reaches the default branch and delivery without deploying an untested
  intermediate state; each receiver must be able to prove its own completion from these receipts.

While the queue owns a PR, its receiver follows the queue receipt rather than rebasing or merging
independently under `$ship`'s ordinary default-branch-advance path. Wait until the receipt proves this
PR merged with the tested batch, explicitly dequeued/rejected it, or names a concrete external gate.
A queued/running receipt remains a continuation state. On head/base change, let the queue rebuild
the candidate under its contract. If ejected, diagnose the recorded reason: fix only a defect
attributed to this PR and re-admit its verified new head, or re-admit the unchanged head after the
queue's evidence clears it. The receiver owns re-admission; a shared batch failure alone does not
prove its PR is defective. Respect supported automatic split/retest and reconcile the current queue
state before re-admitting, so retries do not create competing attempts.

A green combined tree is not automatically a
successful check on every constituent PR; follow the repository's established status and protection
contract. Preserve sources until each receiver's existing completion predicates hold.

## When the capability is absent

Report the gap and retain normal per-PR checks. A skill edit or ordinary dispatch does not authorize
inventing a queue, copying green statuses across SHAs, skipping required checks, or weakening runner
and branch protections. Frame batch CI as a separate repository change with its own acceptance:
independent PRs and reviews, exact candidate proof, correct failure isolation, safe merge/delivery,
and an observed reduction in full-suite executions. Agents coordinate only when that workflow
requires it and the user's assignment authorizes it; there is no extra dispatcher supervision by
default.
