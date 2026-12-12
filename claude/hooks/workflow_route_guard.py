#!/usr/bin/env python3
"""
PreToolUse hook: Block un-routed named/built-in Workflow launches.

Named workflows can inherit the session tier for every agent.
Require an explicit script so the caller can choose a model for each stage.

The Workflow tool resolves scriptPath > script > name, so `name` is only
denied when it is the effective launch source.

Wire-up: register at PreToolUse with matcher "Workflow".

Output contract (Claude Code hooks schema):
  - Exit 0 + JSON with hookSpecificOutput.permissionDecision="deny" → blocks tool
  - Exit 0 with no JSON → falls through (allow)
"""

import json
import sys

DENY_REASON = (
    "Use script or scriptPath to select per-stage models. "
    "Use haiku for lookup, sonnet for verification and the session model for synthesis."
)


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0  # malformed → fall through, don't break the tool call

    tool_input = data.get("tool_input", {}) or {}
    name = tool_input.get("name")
    script = tool_input.get("script")
    script_path = tool_input.get("scriptPath")

    if isinstance(name, str) and name.strip() and not (script or script_path):
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": DENY_REASON,
                    }
                }
            )
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
