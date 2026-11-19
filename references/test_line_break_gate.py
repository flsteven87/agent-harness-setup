#!/usr/bin/env python3
"""Regression tests for the line-break Stop gate."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("line_break_gate", Path(__file__).with_name("line_break_gate.py"))
assert SPEC and SPEC.loader
gate = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = gate
SPEC.loader.exec_module(gate)

PASS = "LINE-BREAK SWEEP PASS sha=0123456789ab targets=1 widths=320-1440/20"


def claude_tool(name: str, payload: dict) -> dict:
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": name, "input": payload}]}}


def claude_result(text: str) -> dict:
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": text}]}}


def claude_text(role: str, text: str) -> dict:
    return {"type": role, "message": {"role": role, "content": [{"type": "text", "text": text}]}}


def codex_exec(code: str) -> dict:
    return {"type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "input": code}}


def codex_output(text: str) -> dict:
    return {"type": "response_item", "payload": {"type": "custom_tool_call_output", "output": text}}


def codex_message(role: str, text: str) -> dict:
    kind = "output_text" if role == "assistant" else "input_text"
    return {"type": "response_item", "payload": {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}}


class GateTest(unittest.TestCase):
    def decide(self, records: list[dict], **extra) -> dict | None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "t.jsonl")
            path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
            return gate.decide({"transcript_path": str(path), **extra})

    def assertBlocks(self, records: list[dict], **extra) -> None:
        self.assertEqual((self.decide(records, **extra) or {}).get("decision"), "block")

    def test_ui_edit_without_verdict_blocks(self) -> None:
        self.assertBlocks([claude_tool("Edit", {"file_path": "/repo/src/Hero.tsx"})])

    def test_sweep_pass_after_edit_clears(self) -> None:
        self.assertIsNone(self.decide([claude_tool("Write", {"file_path": "/r/index.html"}), claude_result(PASS)]))

    def test_edit_after_pass_blocks_again(self) -> None:
        self.assertBlocks([claude_tool("Write", {"file_path": "/r/a.css"}), claude_result(PASS), claude_tool("Edit", {"file_path": "/r/a.css"})])

    def test_declaration_clears_but_quoted_example_does_not(self) -> None:
        edit = claude_tool("Edit", {"file_path": "/r/page.html"})
        self.assertIsNone(self.decide([edit, claude_text("assistant", "LINE-BREAK: N/A — email template, no page renders it")]))
        self.assertBlocks([edit, claude_text("assistant", "```\nLINE-BREAK: PASS — example\n```")])

    def test_last_assistant_message_declaration_clears(self) -> None:
        records = [claude_tool("Edit", {"file_path": "/r/page.html"})]
        self.assertIsNone(self.decide(records, last_assistant_message="Done.\nLINE-BREAK: UNVERIFIED — dev server needs login"))

    def test_non_ui_files_and_reads_pass(self) -> None:
        self.assertIsNone(self.decide([
            claude_tool("Edit", {"file_path": "/r/app.py"}),
            claude_tool("Bash", {"command": "grep -n title index.html 2>&1 | head"}),
            claude_tool("Bash", {"command": "cat docs/page.html > /tmp/copy.txt"}),
        ]))

    def test_shell_writes_count_as_edits(self) -> None:
        for command in ("cat > site/bad.html <<'EOF'\n<p>x</p>\nEOF", "sed -i '' 's/a/b/' styles/main.css",
                        "python3 -c \"Path('t.html').write_text(s)\""):
            with self.subTest(command=command):
                self.assertBlocks([claude_tool("Bash", {"command": command})])

    def test_codex_apply_patch_and_sweep_output(self) -> None:
        patch = codex_exec('text(await tools.apply_patch("*** Begin Patch\\n*** Update File: /r/src/Card.vue\\n@@\\n*** End Patch"));')
        self.assertBlocks([patch])
        self.assertIsNone(self.decide([patch, codex_output(PASS)]))
        self.assertIsNone(self.decide([patch, codex_message("assistant", "LINE-BREAK: N/A — copy only in a JSON fixture")]))

    def test_block_cap_ends_the_loop(self) -> None:
        tag = gate.BLOCK_TAG + " continue"
        records = [codex_exec('apply_patch("*** Add File: /r/x.html\\n")'), codex_message("user", tag), codex_message("user", tag)]
        result = self.decide(records)
        self.assertNotIn("decision", result or {})
        self.assertIn("systemMessage", result or {})

    def test_background_tasks_and_missing_transcript_pass(self) -> None:
        self.assertIsNone(self.decide([claude_tool("Edit", {"file_path": "/r/a.html"})], background_tasks=[{"id": "x"}]))
        self.assertIsNone(gate.decide({"transcript_path": "/nonexistent.jsonl"}))


if __name__ == "__main__":
    unittest.main()
