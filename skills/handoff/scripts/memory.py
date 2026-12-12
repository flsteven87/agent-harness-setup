#!/usr/bin/env python3
"""Progressive disclosure for a repository's shared MEMORY.md.

`index` prints the umbrella: the file's size, `## Current State` and `## Standing Context` verbatim,
then one line per `###` workstream entry carrying its line range and the fields that route the next
action. `show` prints chosen entries or sections verbatim with their line ranges, so an agent reads
and edits only what its task selected. The umbrella is derived on every call, so it cannot drift
from the entries.

Usage:
  memory.py index [--repo DIR | --file PATH]
  memory.py show KEY... [--repo DIR | --file PATH]
  memory.py show --section NAME [--repo DIR | --file PATH]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Field lines as handoff and older checkpoints write them: `- Label: v`, `- **Label (qualifier):** v`,
# `- **Label / other：** v`, and paragraph-style `**Label.** v`. The first label names the field.
_LABEL = r"([A-Z][A-Za-z /]*?)\s*(?:\([^)]*\))?\s*"
FIELD = re.compile(
    rf"^(?:[-*] )?\*\*{_LABEL}[:：.]\*\*\s*(.*)$"
    rf"|^(?:[-*] )?\*\*{_LABEL}\*\*\s*[:：]\s*(.*)$"
    rf"|^[-*] {_LABEL}[:：]\s*(.*)$"
)
NONE_VALUE = re.compile(r"^(none|無)\b", re.I)
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")

# Sections every session needs in full; other note sections are listed and opened on demand.
VERBATIM = ("current state", "standing context")
# Routing fields per section class: Active shows each present field; the others show only the first
# present one, so a parked entry costs one line. (fields, characters kept per field)
ACTIVE = (("priority", "objective", "next", "blocker", "decision", "anchor"), 160, False)
WAITING = (("decision", "blocker", "next"), 140, True)
DEFERRED = (("next",), 100, True)


@dataclass
class Block:
    """A `##` section or a `###` entry: its title, 1-based inclusive line range, and raw lines."""

    title: str
    start: int
    end: int = 0
    lines: list[str] = field(default_factory=list)
    entries: list["Block"] = field(default_factory=list)


def parse(text: str) -> tuple[list[str], list[Block]]:
    """Split MEMORY.md into its preamble and `##` sections, each holding its `###` entries."""
    preamble: list[str] = []
    sections: list[Block] = []
    fence = ""
    for number, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        heading = not fence and not match
        if fence:
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                fence = ""
        elif match:
            fence = match.group(1)
        if heading and line.startswith("## "):
            sections.append(Block(line[3:].strip(), number))
        elif heading and line.startswith("### ") and sections:
            sections[-1].entries.append(Block(line[4:].strip().replace("`", ""), number))
        if not sections:
            preamble.append(line)
            continue
        section = sections[-1]
        section.lines.append(line)
        section.end = number
        if section.entries:
            section.entries[-1].lines.append(line)
            section.entries[-1].end = number
    return preamble, sections


def fields(entry: Block) -> dict[str, str]:
    """First line of each labelled field; continuation lines stay in `show`."""
    found: dict[str, str] = {}
    for line in entry.lines[1:]:
        match = FIELD.match(line)
        if match:
            name, value = [g for g in match.groups() if g is not None][:2]
            label = name.split("/")[0].strip().lower()
            found.setdefault({"blockers": "blocker", "decisions": "decision"}.get(label, label), value.strip())
    return found


def clip(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def section_class(section: str) -> tuple[tuple[str, ...], int, bool]:
    name = section.casefold()
    if "active" in name:
        return ACTIVE
    if any(word in name for word in ("deferred", "inactive", "parked")):
        return DEFERRED
    return WAITING


def span(block: Block) -> str:
    return f"L{block.start}-{block.end}"


def index(path: Path, text: str) -> str:
    _, sections = parse(text)
    total = sum(len(s.entries) for s in sections)
    out = [f"{path} — {len(text)} chars, {total} entries. Open one with `show <key>`."]
    for section in sections:
        name = section.title.casefold()
        if name.startswith(VERBATIM):
            out += ["", f"## {section.title} ({span(section)})", *section.lines[1:]]
            continue
        if not section.entries:
            out += ["", f"## {section.title} ({span(section)}, {len(section.lines)} lines; `show --section`)"]
            continue
        out += ["", f"## {section.title} ({span(section)}, {len(section.entries)} entries)"]
        loose = section.entries[0].start - section.start - 1
        if any(line.strip() for line in section.lines[1 : loose + 1]):
            out.append(f"- (lines outside any entry: L{section.start + 1}-{section.entries[0].start - 1})")
        wanted, limit, first_only = section_class(section.title)
        for entry in section.entries:
            values = fields(entry)
            parts = [
                f"{label.capitalize()}: {clip(values[label], limit)}"
                for label in wanted
                if values.get(label) and not (label in ("blocker", "decision") and NONE_VALUE.match(values[label]))
            ][: 1 if first_only else None]
            out.append(f"- {entry.title} [{span(entry)}]" + "".join(f"\n  {part}" for part in parts))
    return "\n".join(out).strip() + "\n"


def show(text: str, keys: list[str], section_name: str | None) -> str:
    _, sections = parse(text)
    if section_name:
        wanted = section_name.casefold()
        matches = [s for s in sections if s.title.casefold().startswith(wanted)]
        if len(matches) != 1:
            raise SystemExit(f"memory: section {section_name!r} matched {[s.title for s in matches]}")
        return f"{span(matches[0])}\n" + "\n".join(matches[0].lines) + "\n"
    entries = [(s, e) for s in sections for e in s.entries]
    out = []
    for key in keys:
        bare = key.replace("`", "").strip()
        exact = [(s, e) for s, e in entries if e.title == bare]
        found = exact or [(s, e) for s, e in entries if bare.casefold() in e.title.casefold()]
        if len(found) != 1:
            raise SystemExit(f"memory: key {key!r} matched {[e.title for _, e in found]}")
        section, entry = found[0]
        out.append(f"## {section.title} · {span(entry)}\n" + "\n".join(entry.lines))
    return "\n\n".join(out) + "\n"


def memory_path(args: argparse.Namespace) -> Path:
    if args.file:
        return Path(args.file)
    porcelain = subprocess.run(
        ["git", "-C", args.repo, "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    first = next((line for line in porcelain.stdout.splitlines() if line.startswith("worktree ")), "")
    if not first:
        raise SystemExit(f"memory: {args.repo} is not inside a Git repository; pass --file")
    return Path(first.removeprefix("worktree "), "MEMORY.md")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Progressive disclosure for a repository's MEMORY.md.")
    parser.add_argument("command", choices=("index", "show"))
    parser.add_argument("keys", nargs="*")
    parser.add_argument("--section")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--repo", default=".")
    where.add_argument("--file")
    args = parser.parse_args(argv)
    path = memory_path(args)
    if not path.exists():
        print(f"NO_MEMORY {path}")
        return 2
    text = path.read_text(encoding="utf-8")
    if args.command == "index":
        sys.stdout.write(index(path, text))
    elif not args.keys and not args.section:
        parser.error("show needs KEY... or --section NAME")
    else:
        sys.stdout.write(show(text, args.keys, args.section))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
