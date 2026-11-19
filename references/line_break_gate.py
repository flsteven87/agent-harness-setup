#!/usr/bin/env python3
"""Stop hook for Claude Code and Codex: rendered text edited this session needs a line-break verdict.

An edit is a tool call that writes a markup, style or component file (Claude Edit/Write/MultiEdit,
an apply_patch file header, or a shell or script write naming such a file). A verdict is a sweep
result `LINE-BREAK SWEEP PASS sha=<hex>` in tool output, or an assistant line
`LINE-BREAK: PASS|N/A|UNVERIFIED — <evidence or reason>`. When the last edit comes after the last
verdict, the stop is blocked with the sweep command, at most MAX_BLOCKS times per edit, so the gate
always ends.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MAX_BLOCKS = 2
BLOCK_TAG = "[line-break-gate]"
UI_EXT = r"\.(?:html?|css|scss|sass|less|[jt]sx|vue|svelte|astro|mdx)\b"
UI_PATH = re.compile(r"[\w./~@-]+" + UI_EXT)
EDIT_TOOLS = {"Edit", "Write", "MultiEdit"}
PATCH_FILE = re.compile(r"\*\*\* (?:Add|Update) File: (\S+)")
SHELL_WRITE = re.compile(r"sed -i|perl -pi|write_text\(|\.write\(|open\([^)]*['\"][wa]")
REDIRECT_UI = re.compile(r"(?:>>?|\btee(?: -a)?)\s*['\"]?[\w./~@$-]+" + UI_EXT)
SWEEP_PASS = re.compile(r"LINE-BREAK SWEEP PASS sha=[0-9a-f]{12}")
DECLARED = re.compile(r"^[#*\s>-]*LINE-BREAK:\s*(PASS|N/A|UNVERIFIED)\b", re.M)
QUOTED = re.compile(r"^\s*(```|~~~).*?^\s*\1[^\n]*$", re.M | re.S)
PREFILTER = ("LINE-BREAK", BLOCK_TAG, ".htm", ".css", ".scss", ".sass", ".less", ".jsx", ".tsx", ".vue", ".svelte", ".astro", ".mdx")
SWEEP = "uv run --no-project --with playwright python ~/.agents/references/line_break_sweep.py <url-or-html-path>..."


def writes_ui(name: str, payload: object) -> bool:
    """True when one tool call writes a rendered-text file."""
    if name in EDIT_TOOLS and isinstance(payload, dict):
        return bool(UI_PATH.fullmatch(str(payload.get("file_path", "")).rsplit("/", 1)[-1]))
    text = payload if isinstance(payload, str) else json.dumps(payload)
    if any(UI_PATH.search(path) for path in PATCH_FILE.findall(text)):
        return True
    return bool(REDIRECT_UI.search(text) or (UI_PATH.search(text) and SHELL_WRITE.search(text)))


def events(record: dict) -> list[tuple[str, str]]:
    """Map one transcript record to ('edit'|'verdict'|'block', '') events.

    Claude records carry message.content blocks; Codex records carry a response_item payload.
    """
    out: list[tuple[str, str]] = []
    payload = record.get("payload") if record.get("type") == "response_item" else None
    if isinstance(payload, dict):  # Codex
        kind = payload.get("type")
        if kind in ("custom_tool_call", "function_call"):
            if writes_ui(str(payload.get("name", "")), payload.get("input") or payload.get("arguments") or ""):
                out.append(("edit", ""))
        elif kind in ("custom_tool_call_output", "function_call_output"):
            if SWEEP_PASS.search(json.dumps(payload.get("output", ""))):
                out.append(("verdict", ""))
        elif kind == "message":
            text = "\n".join(c.get("text", "") for c in payload.get("content", []) if isinstance(c, dict))
            out += message_events(payload.get("role", ""), text)
        return out
    message = record.get("message")
    if not isinstance(message, dict):
        return out
    content = message.get("content")
    role = "assistant" if record.get("type") == "assistant" else "user"
    if isinstance(content, str):
        return message_events(role, content)
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "tool_use" and writes_ui(str(block.get("name", "")), block.get("input", {})):
            out.append(("edit", ""))
        elif block.get("type") == "tool_result" and SWEEP_PASS.search(json.dumps(block.get("content", ""))):
            out.append(("verdict", ""))
        elif block.get("type") == "text":
            out += message_events(role, block.get("text", ""))
    return out


def message_events(role: str, text: str) -> list[tuple[str, str]]:
    if role == "assistant":
        return [("verdict", "")] if DECLARED.search(QUOTED.sub("", text)) else []
    return [("block", "")] if BLOCK_TAG in text else []


def state(transcript: Path) -> tuple[bool, int]:
    """(an edit is unverified, gate blocks since that edit)."""
    pending, blocks = False, 0
    with transcript.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not any(token in line for token in PREFILTER):  # stay cheap on long transcripts
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            for kind, _ in events(record):
                if kind == "edit":
                    pending, blocks = True, 0
                elif kind == "verdict":
                    pending = False
                elif pending:
                    blocks += 1
    return pending, blocks


def decide(hook_input: dict) -> dict | None:
    path = hook_input.get("transcript_path")
    if not path or not Path(path).is_file() or hook_input.get("background_tasks"):
        return None
    pending, blocks = state(Path(path))
    last = hook_input.get("last_assistant_message")
    if not pending or (isinstance(last, str) and DECLARED.search(QUOTED.sub("", last))):
        return None
    if blocks >= MAX_BLOCKS:
        return {"systemMessage": f"{BLOCK_TAG} Rendered text edited without a line-break verdict; stopping unverified."}
    return {
        "decision": "block",
        "reason": (
            f"{BLOCK_TAG} This session edited rendered text after its last line-break verdict "
            f"({blocks + 1}/{MAX_BLOCKS}). Follow ~/.agents/references/line-breaking.md: run `{SWEEP}` "
            "on every page the edits render, fix its errors, and rerun until it passes. Without a "
            "sweepable page, end with one line `LINE-BREAK: N/A — <why no page renders this text>` or "
            "`LINE-BREAK: UNVERIFIED — <what blocked the sweep>`."
        ),
    }


def main() -> int:
    try:
        hook_input = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    result = decide(hook_input)
    if result:
        print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
