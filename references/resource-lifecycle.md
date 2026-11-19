# Resource Lifecycle

Before launching a local service, test runner, browser, emulator, or tool server, inspect existing
instances and reuse one only when its owner, environment, and isolation scope match the task.
Start only the components needed for the current check. Keep the handles needed to stop each
task-created resource and its descendants through its owning manager or stop command.

Arrange cleanup when creating the resource, using the runner's teardown, `finally`, or a shell
trap for success, failure, and interruption. Release it when its last task consumer finishes.
Before deleting temporary directories or reporting completion, verify that owned processes and
descendants have exited, containers are stopped, and their listeners are gone. A failed stop is
unfinished cleanup; preserve the handle and report the exact retry action.

For a pre-existing or shared resource, establish ownership, task completion, and current consumers
before stopping it; age or an idle connection snapshot alone is insufficient. Preserve resources
used by active work. An intentionally retained runtime needs an owner, reason, and stop command
in the existing task checkpoint; closing an agent turn or terminal is not proof of release.

Clean up agent-created development artifacts automatically when their development or verification
task is complete. This includes temporary files, generated build outputs, and the Docker resources
below. This is standing authorization, including artifacts
from earlier sessions when ownership and task completion are established; neither a merged commit
nor a registry copy is required. Check current references and active tasks, then verify and report
removal. Preserve active resources, deliverables, unique source changes, and persistent data; the
profile's confirmation rules still apply to protected deletions.

## Docker

Leave no trace: at task end, Docker holds nothing the task created except the project dev image it
rebuilt in place.

- **Reuse the project image.** Each service keeps one stable local tag, the one the repository's
  scripts use or `<repo>-<service>:dev`. Rebuilding that tag supersedes the previous image, which
  becomes dangling and is pruned.
- **Label temporary work.** Give every one-off image, container, volume, and network
  `--label dev.task=<worktree or task id>`; run containers with `--rm`, and remove the rest by that
  label in the task's cleanup trap.
- **Release builds end with the local copy removed.** Once the pushed digest is deployed and
  verified, `docker image rm` every tag the release built (`:<sha>`, `:latest`); the registry holds
  the artifact.
- **Scope.** Task cleanup removes what the task created, by tag or label. Machine-wide pruning
  belongs to `$mac-space`, which checks every project's consumers first.
- **This Mac's VM is small.** The owner capped Docker Desktop at 4 GB of the Mac's 16 GB and made
  postiz-local and buzz-prod on-demand stacks (2026-10-21: 「都改成用時才開」「Docker 幫我降低到
  4G」). Stop a stack when its last consumer finishes so Resource Saver can pause the VM and return
  its memory. Restarting Docker deletes every running `--rm` container, so check their consumers
  first.

Done when `docker ps -a --filter label=dev.task=<id>` and
`docker image ls --filter label=dev.task=<id>` are empty, no tag the task built or pushed remains
beyond the rebuilt project tag, and the report names what was removed.
