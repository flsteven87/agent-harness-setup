#!/usr/bin/env python3
"""Sweep rendered pages across viewport widths with audit-line-breaks.js and print one verdict.

    uv run --no-project --with playwright python ~/.agents/references/line_break_sweep.py \
        <url-or-html-path>... [--min 320] [--max 1440] [--step 20] [--wait-for <css>]

Runs in the installed Google Chrome through Playwright. Error findings are grouped by element and
issue with the widths they occur at; advisories are counted. The last line is the verdict the
line-break Stop gate reads: PASS with a digest, FAIL with the error count, or UNVERIFIED with the
reason. Exit status 0, 1 and 2 match them.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path

AUDIT = Path(__file__).with_name("audit-line-breaks.js")
SETTLE = "() => document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))"


def target_url(target: str) -> str:
    if "://" in target:
        return target
    path = Path(target).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(target)
    return path.as_uri()


def spans(widths: list[int], step: int) -> str:
    """Collapse sorted widths into ranges: [320, 340, 360, 600] -> '320–360, 600'."""
    out, start, prev = [], widths[0], widths[0]
    for w in widths[1:] + [None]:
        if w is not None and w - prev == step:
            prev = w
            continue
        out.append(f"{start}" if start == prev else f"{start}–{prev}")
        if w is not None:
            start = prev = w
    return ", ".join(out)


def sweep(urls: list[str], widths: list[int], wait_for: str | None) -> tuple[dict, Counter]:
    from playwright.sync_api import sync_playwright

    errors: dict[tuple, dict] = {}
    advisories: Counter = Counter()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        try:
            page = browser.new_page()
            for url in urls:
                page.goto(url, wait_until="load")
                if wait_for:
                    page.wait_for_selector(wait_for)
                page.add_script_tag(content=AUDIT.read_text(encoding="utf-8"))
                for width in widths:
                    page.set_viewport_size({"width": width, "height": 900})
                    page.evaluate(SETTLE)
                    for f in page.evaluate("() => auditLineBreaks(document.body)"):
                        if f["severity"] != "error":
                            advisories[f["issue"]] += 1
                            continue
                        key = (url, f["selector"], f["issue"], f.get("word", ""))
                        entry = errors.setdefault(key, {**f, "url": url, "widths": []})
                        entry["widths"].append(width)
        finally:
            browser.close()
    return errors, advisories


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("targets", nargs="+", help="URL or local HTML file")
    parser.add_argument("--min", type=int, default=320)
    parser.add_argument("--max", type=int, default=1440)
    parser.add_argument("--step", type=int, default=20)
    parser.add_argument("--wait-for", help="CSS selector that marks the page as rendered")
    args = parser.parse_args(argv)
    widths = list(range(args.min, args.max + 1, args.step))
    try:
        urls = [target_url(t) for t in args.targets]
        errors, advisories = sweep(urls, widths, args.wait_for)
    except Exception as error:  # a page or browser that cannot run is unverified, never a pass
        reason = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        print(f"LINE-BREAK SWEEP UNVERIFIED reason={reason}")
        return 2
    by_url = defaultdict(list)
    for entry in errors.values():
        by_url[entry["url"]].append(entry)
    for url, entries in by_url.items():
        print(url)
        for e in sorted(entries, key=lambda e: (e["selector"], e["issue"])):
            detail = f" word={e['word']}" if e.get("word") else f" last={e['lastLine']!r}"
            print(f"  {e['issue']} {e['selector']}{detail} text={e['text']!r} widths={spans(e['widths'], args.step)}")
    if advisories:
        print("advisories: " + ", ".join(f"{issue} ×{n}" for issue, n in sorted(advisories.items())))
    if errors:
        print(f"LINE-BREAK SWEEP FAIL errors={len(errors)}")
        return 1
    digest = hashlib.sha256("\n".join([AUDIT.read_text(encoding="utf-8"), *urls, str(widths)]).encode()).hexdigest()
    print(f"LINE-BREAK SWEEP PASS sha={digest[:12]} targets={len(urls)} widths={args.min}-{args.max}/{args.step}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
