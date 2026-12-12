#!/usr/bin/env python3
"""Source selection, change mapping, update scheduling, extract gathering and page-contract tests for wiki.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("wiki.py")

PAGE = """---
name: {slug}
description: Test page.
---

- Plus costs 3 USD. [src: docs/pricing.md#plus · 2026-11-01]
- The first decision stands. [src: docs/adr/0001.md · 2026-10-01]
{extra}
"""


def run(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args, "--repo", str(repo)], capture_output=True, text=True
    )


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class WikiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        for path, text in {
            "docs/pricing.md": "# Plus\n3 USD\n",
            "docs/adr/0001.md": "# ADR\n",
            "MEMORY.md": "cache\n",
            "docs/evidence/raw.md": "raw\n",
        }.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.wiki = self.repo / "docs/wiki"
        self.wiki.mkdir()
        (self.wiki / "wiki.json").write_text(
            json.dumps({"sources": ["docs/**/*.md"], "exclude": ["docs/evidence/**"]})
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def write_page(self, slug: str, extra: str = "") -> None:
        (self.wiki / f"{slug}.md").write_text(PAGE.format(slug=slug, extra=extra))

    def test_sources_follow_globs_and_skip_wiki_and_excludes(self):
        self.write_page("pricing")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "page")
        out = run(self.repo, "sources").stdout
        self.assertIn("docs/pricing.md", out)
        self.assertIn("docs/adr/0001.md", out)
        self.assertNotIn("MEMORY.md", out)
        self.assertNotIn("docs/evidence/raw.md", out)
        self.assertNotIn("docs/wiki/", out)

    def test_check_passes_a_contract_page_and_flags_breaks(self):
        self.write_page("pricing", "See [[plans]].")
        (self.wiki / "_index.md").write_text("# Wiki\n\n## Money\n[[pricing]] — prices\n")
        result = run(self.repo, "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("dead link [[plans]]", result.stdout)
        self.write_page("pricing")
        self.write_page("orphan")
        result = run(self.repo, "check")
        self.assertIn("orphan.md: no _index.md entry", result.stdout)
        (self.wiki / "orphan.md").unlink()
        result = run(self.repo, "check")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_check_flags_missing_source_and_wrong_name(self):
        (self.wiki / "pricing.md").write_text(
            "---\nname: other\ndescription: d\n---\n- x [src: docs/gone.md · undated]\n"
        )
        (self.wiki / "_index.md").write_text("[[pricing]] — p\n")
        out = run(self.repo, "check").stdout
        self.assertIn("cites untracked or missing source docs/gone.md", out)
        self.assertIn("frontmatter name must equal 'pricing'", out)

    def test_check_flags_a_source_no_page_cites(self):
        (self.wiki / "pricing.md").write_text(
            "---\nname: pricing\ndescription: d\n---\n- x [src: docs/pricing.md · undated]\n"
        )
        (self.wiki / "_index.md").write_text("[[pricing]] — p\n")
        result = run(self.repo, "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/adr/0001.md: no page cites it", result.stdout)

    def build(self) -> None:
        self.write_page("pricing")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "page")
        self.assertEqual(run(self.repo, "stamp", "--full", "--at", "HEAD").returncode, 0)

    def edit(self, path: str, text: str) -> None:
        (self.repo / path).write_text(text)
        git(self.repo, "commit", "-qam", path)

    def test_changed_maps_source_edits_to_citing_pages(self):
        self.build()
        self.edit("docs/pricing.md", "# Plus\n4 USD\n")
        out = run(self.repo, "changed").stdout
        self.assertIn("M docs/pricing.md", out)
        self.assertIn("cited by docs/wiki/pricing.md", out)
        self.assertIn("1 changed of 2 sources", out)
        self.assertNotIn("REBUILD", out)

    def test_changed_and_sources_name_sources_with_uncommitted_edits(self):
        self.build()
        self.edit("docs/pricing.md", "# Plus\n4 USD\n")
        self.assertNotIn("uncommitted:", run(self.repo, "changed").stdout)
        (self.repo / "docs/pricing.md").write_text("# Plus\ndraft\n")
        (self.repo / "docs/adr/0001.md").write_text("# ADR\ndraft\n")
        (self.repo / "docs/new-draft.md").write_text("untracked\n")
        for command in ("changed", "sources"):
            out = run(self.repo, command).stdout
            self.assertIn("uncommitted: docs/pricing.md", out)
            self.assertNotIn("new-draft", out)
        self.assertNotIn("uncommitted: docs/adr/0001.md", run(self.repo, "changed").stdout)
        self.assertIn("uncommitted: docs/adr/0001.md", run(self.repo, "sources").stdout)

    def test_stamp_records_the_read_commit_not_a_later_head(self):
        self.build()
        self.assertNotEqual(run(self.repo, "stamp").returncode, 0)
        read_at = subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip()
        self.edit("docs/pricing.md", "# Plus\n4 USD\n")
        self.assertEqual(run(self.repo, "stamp", "--at", read_at).returncode, 0)
        self.assertIn("M docs/pricing.md", run(self.repo, "changed").stdout)

    def test_due_exits_zero_only_when_sources_changed(self):
        self.assertEqual(run(self.repo, "due").returncode, 2)
        self.build()
        self.assertEqual(run(self.repo, "due").returncode, 1)
        self.edit("docs/pricing.md", "# Plus\n4 USD\n")
        self.assertEqual(run(self.repo, "due").returncode, 0)
        self.assertEqual(run(self.repo, "stamp", "--at", "HEAD").returncode, 0)
        self.assertEqual(run(self.repo, "due").returncode, 1)

    def test_rebuild_counts_from_the_full_build_across_updates(self):
        self.build()
        self.edit("docs/pricing.md", "# Plus\n4 USD\n")
        self.assertEqual(run(self.repo, "stamp", "--at", "HEAD").returncode, 0)
        self.edit("docs/adr/0001.md", "# ADR\nrevised\n")
        out = run(self.repo, "changed").stdout
        self.assertIn("1 changed of 2 sources", out)
        self.assertIn("2 since the full build", out)
        self.assertIn("REBUILD", out)
        self.assertIn("stamp --full --at", out)

    def make_extracts(self) -> Path:
        extracts = self.repo / "extract"
        extracts.mkdir()
        (extracts / "01.md").write_text("## pricing\n- a\n## other\n- b\n## _conflicts\n- k\n")
        (extracts / "02.md").write_text("## pricing (from the 2026 note)\n- c\n")
        return extracts

    def tool(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)

    def test_gather_collects_one_heading_across_extracts(self):
        out = self.tool("gather", "pricing", "--extracts", str(self.make_extracts())).stdout
        self.assertIn("- a", out)
        self.assertIn("- c", out)
        self.assertNotIn("- b", out)

    def test_plan_requires_full_coverage_then_writes_writer_inputs(self):
        extracts = self.make_extracts()
        plan, out = self.repo / "plan.md", self.repo / "inputs"
        plan.write_text("## W1\nmoney | pricing | Prices | pricing\n")
        result = self.tool("plan", "--plan", str(plan), "--extracts", str(extracts), "--out", str(out))
        self.assertEqual(result.returncode, 1)
        self.assertIn("unmapped heading: other", result.stdout)
        plan.write_text("## W1\nmoney | pricing | Prices | pricing\n## W2\nmisc | other | Other | other\n")
        result = self.tool("plan", "--plan", str(plan), "--extracts", str(extracts), "--out", str(out))
        self.assertEqual(result.returncode, 0, result.stdout)
        w1 = (out / "W1.md").read_text()
        self.assertIn("- a", w1)
        self.assertIn("- c", w1)
        self.assertNotIn("- b", w1)
        self.assertIn("- k", (out / "conflicts.md").read_text())

    def test_index_lists_every_page_by_folder(self):
        (self.wiki / "money").mkdir()
        (self.wiki / "money/pricing.md").write_text(PAGE.format(slug="pricing", extra=""))
        self.assertEqual(run(self.repo, "index", "--title", "Demo").returncode, 0)
        index = (self.wiki / "_index.md").read_text()
        self.assertIn("# Demo knowledge wiki", index)
        self.assertIn("## Money", index)
        self.assertIn("[[pricing]] — Test page.", index)
        self.assertEqual(run(self.repo, "check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
