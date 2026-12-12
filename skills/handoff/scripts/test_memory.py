#!/usr/bin/env python3
"""Regression tests for MEMORY.md progressive disclosure."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import memory  # noqa: E402

MEMORY = """# Project Memory

## Current State

- Sync: main = origin/main.

## Standing Context

- Commit only your own paths.

## Active Workstreams

### `github:owner/repo#12`

- **Priority:** 1 (owner, 2026-11-01)
- **Objective:** Members see their season summary.
- **State:** Backend done; frontend pending.
- **Next:** Build the summary card.
- **Blocker:** None.
- **Anchor:** `feature/summary`, `abc1234`, clean.

## Waiting on Decisions or External Evidence

### release:1.0.2

- **Objective:** Ship 1.0.2.
- **Next:** Submit after the owner answers.
- **Decision:** Answer App Privacy now (recommended) or later.

```text
### not-an-entry
```

### release:anthropic-consent

- **Blocker:** Reviewer reply.

## Deferred Workstreams

### android-port

- **Next:** Resume when a Play Console track exists.

## Retained Context

- Backup custody at ~/.local/state/x until 2026-12-01.
"""


class MemoryTest(unittest.TestCase):
    def test_index_shows_umbrella_and_hides_detail(self) -> None:
        out = memory.index(Path("MEMORY.md"), MEMORY)
        self.assertIn("- Sync: main = origin/main.", out)
        self.assertIn("- Commit only your own paths.", out)
        self.assertIn("- github:owner/repo#12 [L13-21]", out)
        self.assertIn("Priority: 1 (owner, 2026-11-01)", out)
        self.assertIn("Anchor: `feature/summary`", out)
        self.assertNotIn("Blocker: None", out)
        self.assertNotIn("Backend done", out)
        # A parked entry costs one routing line: the decision outranks next.
        self.assertIn("Decision: Answer App Privacy now", out)
        self.assertNotIn("Submit after the owner answers", out)
        self.assertNotIn("not-an-entry", out)
        self.assertIn("Next: Resume when a Play Console track exists.", out)
        self.assertNotIn("Backup custody", out)
        self.assertIn("## Retained Context (L44-46, 3 lines; `show --section`)", out)

    def test_show_returns_exact_entry_lines(self) -> None:
        out = memory.show(MEMORY, ["release:1.0.2"], None)
        self.assertTrue(out.startswith("## Waiting on Decisions or External Evidence · L24-33\n### release:1.0.2"))
        self.assertIn("### not-an-entry", out)  # fenced content stays inside its entry
        self.assertNotIn("anthropic-consent", out)
        lines = MEMORY.splitlines()
        self.assertEqual(lines[23], "### release:1.0.2")

    def test_show_rejects_ambiguous_key_and_reads_sections(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            memory.show(MEMORY, ["release"], None)
        self.assertIn("release:anthropic-consent", str(raised.exception))
        self.assertIn("Backup custody", memory.show(MEMORY, [], "retained"))

    def test_main_reports_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(memory.main(["index", "--file", str(Path(tmp, "MEMORY.md"))]), 2)


if __name__ == "__main__":
    unittest.main()
