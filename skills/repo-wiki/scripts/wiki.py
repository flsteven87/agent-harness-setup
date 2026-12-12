#!/usr/bin/env python3
"""Deterministic helpers for a repository's knowledge wiki (docs/wiki/).

Commands (run from anywhere; --repo defaults to the current Git top level):
  sources [--batches KB --out DIR]  list the sources wiki.json selects; pack into batch lists
  changed                 source changes since wiki.json's built_from commit, with the pages citing each
  due                     exit 0 when sources changed since built_from, 1 when the wiki is current,
                          2 when it cannot tell (a scheduler's precheck skips a run only on 1)
  gather --extracts DIR SLUG...      print every extract section headed by one of the slugs
  plan --plan FILE --extracts DIR --out DIR  verify every heading maps to one page; write writer inputs
  index [--title NAME]    write _index.md from page folders and frontmatter descriptions
  check                   validate the page contract and source coverage; exit 1 on any failure
  stamp --at COMMIT [--full]  record the commit the sources were read at as built_from;
                          --full also records it as full_build, after a build from every source

wiki.json: {"sources": [git pathspec globs], "exclude": [globs], "built_from": "<sha>", "full_build": "<sha>"}
built_from moves with every update; full_build is the baseline the rebuild rule counts from.
Fact lines cite sources as [src: <repo path>[#anchor] · <date>].
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

WIKI_DIR = Path("docs/wiki")
SRC_RE = re.compile(r"\[src: ([^\]#·]+?)\s*(?:#[^\]·]*)?\s*·")
LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
MAX_PAGE_BYTES = 100_000


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def load_config(repo: Path) -> dict:
    path = repo / WIKI_DIR / "wiki.json"
    if not path.exists():
        sys.exit(f"missing {path}; write it first (see SKILL.md, Build step 1)")
    return json.loads(path.read_text())


def pathspecs(config: dict) -> list[str]:
    specs = [f":(glob){g}" for g in config["sources"]]
    specs += [f":(glob,exclude){g}" for g in config.get("exclude", [])]
    specs.append(f":(exclude){WIKI_DIR}/**")
    return specs


def source_files(repo: Path, config: dict) -> list[str]:
    return sorted(filter(None, git(repo, "ls-files", "--", *pathspecs(config)).splitlines()))


def print_uncommitted(repo: Path, config: dict, among: set[str] | None = None) -> None:
    """Sources whose working copy differs from HEAD: another session's draft, to read at the commit."""
    status = git(repo, "status", "--porcelain", "--", *pathspecs(config))
    for line in status.splitlines():
        if not line.startswith("??") and (among is None or line[3:] in among):
            print(f"uncommitted: {line[3:]} (read it with git show <read commit>:<path>)")


def pages(repo: Path) -> list[Path]:
    root = repo / WIKI_DIR
    return sorted(p for p in root.rglob("*.md") if not p.name.startswith("_"))


def cmd_sources(repo: Path, batch_kb: int | None, out: Path | None) -> None:
    config = load_config(repo)
    files = [(f, (repo / f).stat().st_size) for f in source_files(repo, config)]
    if not batch_kb:
        for f, size in files:
            print(f"{size:>9} {f}")
        print(f"{len(files)} files, {sum(s for _, s in files) // 1024} KB at commit {head(repo)}")
        print_uncommitted(repo, config)
        return
    budget = batch_kb * 1024
    batches: list[list[tuple[str, int]]] = []
    for f, size in sorted(files, key=lambda x: -x[1]):
        for batch in batches:
            if sum(s for _, s in batch) + size <= budget:
                batch.append((f, size))
                break
        else:
            batches.append([(f, size)])
    if out:
        out.mkdir(parents=True, exist_ok=True)
    for i, batch in enumerate(batches, 1):
        print(f"## batch {i:02d} ({sum(s for _, s in batch) // 1024} KB)")
        for f, _ in sorted(batch):
            print(f)
        if out:
            (out / f"{i:02d}.txt").write_text("".join(f + "\n" for f, _ in sorted(batch)))


def citing_pages(repo: Path) -> dict[str, set[str]]:
    cited: dict[str, set[str]] = {}
    for page in pages(repo):
        for src in SRC_RE.findall(page.read_text()):
            cited.setdefault(src.strip(), set()).add(str(page.relative_to(repo)))
    return cited


def head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def baselines(config: dict) -> tuple[str, str]:
    missing = [key for key in ("built_from", "full_build") if not config.get(key)]
    if missing:
        sys.exit(f"wiki.json has no {' or '.join(missing)}; a full build ends with stamp --full --at <commit>")
    return config["built_from"], config["full_build"]


def changed_rows(repo: Path, config: dict, base: str) -> list[list[str]]:
    diff = git(repo, "diff", "--name-status", "--find-renames", f"{base}..HEAD", "--", *pathspecs(config))
    return [line.split("\t") for line in diff.splitlines() if line]


def cmd_changed(repo: Path) -> None:
    config = load_config(repo)
    built, full = baselines(config)
    cited = citing_pages(repo)
    rows = changed_rows(repo, config, built)
    for row in rows:
        status, paths = row[0][0], row[1:]
        print(f"{status} {' -> '.join(paths)}")
        for page in sorted(cited.get(paths[0], ())):
            print(f"    cited by {page}")
    total = len(source_files(repo, config))
    since_full = len(changed_rows(repo, config, full))
    print(f"{len(rows)} changed of {total} sources since {built[:10]}; {since_full} since the full build {full[:10]}")
    rebuild = since_full * 2 > total
    if rebuild:
        print("REBUILD: more than half the sources changed since the full build")
    print_uncommitted(repo, config, {path for row in rows for path in row[1:]})
    print(f"finish with: stamp {'--full ' if rebuild else ''}--at {head(repo)}")


def cmd_due(repo: Path) -> int:
    config = load_config(repo)
    built, _ = baselines(config)
    count = len(changed_rows(repo, config, built))
    print(f"{count} source changes since {built[:10]}")
    return 0 if count else 1


def cmd_check(repo: Path) -> int:
    root = repo / WIKI_DIR
    errors: list[str] = []
    all_pages = pages(repo)
    slugs: dict[str, Path] = {}
    for page in all_pages:
        rel = page.relative_to(repo)
        if page.stem in slugs:
            errors.append(f"{rel}: slug duplicates {slugs[page.stem].relative_to(repo)}")
        slugs[page.stem] = page
    tracked = set(git(repo, "ls-files").splitlines())
    cited = citing_pages(repo)
    for src in source_files(repo, load_config(repo)):
        if src not in cited:
            errors.append(f"{src}: no page cites it; carry its facts or add it to wiki.json exclude")
    index = root / "_index.md"
    index_text = index.read_text() if index.exists() else ""
    if not index_text:
        errors.append(f"{WIKI_DIR}/_index.md missing or empty")
    indexed = LINK_RE.findall(index_text)
    for slug in sorted({s for s in indexed if indexed.count(s) > 1}):
        errors.append(f"_index.md lists [[{slug}]] more than once")
    for slug in sorted(set(indexed) - set(slugs)):
        errors.append(f"_index.md links missing page [[{slug}]]")
    for page in all_pages:
        rel = page.relative_to(repo)
        text = page.read_text()
        if len(text.encode()) > MAX_PAGE_BYTES:
            errors.append(f"{rel}: over {MAX_PAGE_BYTES // 1000} KB; split it")
        meta = re.match(r"---\n(.*?)\n---\n", text, re.S)
        fields = dict(
            line.split(":", 1) for line in (meta.group(1).splitlines() if meta else []) if ":" in line
        )
        if fields.get("name", "").strip() != page.stem:
            errors.append(f"{rel}: frontmatter name must equal '{page.stem}'")
        if not fields.get("description", "").strip():
            errors.append(f"{rel}: frontmatter description missing")
        if page.stem not in indexed:
            errors.append(f"{rel}: no _index.md entry")
        srcs = SRC_RE.findall(text)
        if not srcs:
            errors.append(f"{rel}: no [src: …] citation")
        for src in sorted({s.strip() for s in srcs} - tracked):
            errors.append(f"{rel}: cites untracked or missing source {src}")
        for slug in sorted(set(LINK_RE.findall(text)) - set(slugs)):
            errors.append(f"{rel}: dead link [[{slug}]]")
    for line in errors:
        print(line)
    print(f"{len(all_pages)} pages, {len(errors)} problems")
    return 1 if errors else 0


HEADING_RE = re.compile(r"^## (\S+)")


def gather(extracts: Path, slugs: set[str]) -> str:
    """Every extract section whose heading slug is in slugs; trailing heading notes are ignored."""
    out: list[str] = []
    for extract in sorted(extracts.glob("*.md")):
        section: list[str] | None = None
        for line in extract.read_text().splitlines() + ["## "]:
            if line.startswith("## "):
                if section:
                    out.append("\n".join(section) + "\n")
                match = HEADING_RE.match(line)
                slug = match.group(1) if match else ""
                section = [f"## {slug} (from {extract.name})"] if slug in slugs else None
            elif section is not None:
                section.append(line)
    return "\n".join(out)


def extract_slugs(extracts: Path) -> set[str]:
    return {
        m.group(1)
        for extract in extracts.glob("*.md")
        for m in map(HEADING_RE.match, extract.read_text().splitlines())
        if m and m.group(1) != "_conflicts"
    }


def read_plan(plan: Path) -> dict[str, list[list[str]]]:
    """## W<n> groups of `folder | slug | scope | heading, heading` rows."""
    groups: dict[str, list[list[str]]] = {}
    writer = None
    for line in plan.read_text().splitlines():
        if line.startswith("## "):
            writer = line[3:].strip()
            groups[writer] = []
        elif writer and line.count(" | ") == 3:
            folder, slug, scope, heads = (part.strip() for part in line.split(" | "))
            groups[writer].append([folder, slug, scope, *[h.strip() for h in heads.split(",") if h.strip()]])
    return groups


def cmd_plan(plan: Path, extracts: Path, out: Path) -> int:
    groups = read_plan(plan)
    mapped = [h for rows in groups.values() for row in rows for h in row[3:]]
    found = extract_slugs(extracts)
    problems = [f"unmapped heading: {h}" for h in sorted(found - set(mapped))]
    problems += [f"heading not in any extract: {h}" for h in sorted(set(mapped) - found)]
    problems += [f"heading mapped twice: {h}" for h in sorted({h for h in mapped if mapped.count(h) > 1})]
    slugs = [row[1] for rows in groups.values() for row in rows]
    problems += [f"page slug used twice: {s}" for s in sorted({s for s in slugs if slugs.count(s) > 1})]
    for line in problems:
        print(line)
    if problems:
        return 1
    out.mkdir(parents=True, exist_ok=True)
    (out / "conflicts.md").write_text(gather(extracts, {"_conflicts"}))
    for writer, rows in groups.items():
        pages = "\n".join(" | ".join([r[0], r[1], r[2], ", ".join(r[3:])]) for r in rows)
        facts = gather(extracts, {h for r in rows for h in r[3:]})
        (out / f"{writer}.md").write_text(
            f"# Input for writer {writer}\n\n## Your pages (folder | slug | scope | headings)\n{pages}\n\n# Extracted facts\n\n{facts}"
        )
        print(f"{writer}: {len(rows)} pages, {facts.count(chr(10) + '- ')} facts, {len(facts) // 1024} KB")
    return 0


INDEX_HEAD = """# {title} knowledge wiki

A derived view of this repository's documents for questions that span several of them. Start
here, open the page whose line matches the question, and follow its double-bracket links.

- Each fact ends with `[src: <path>#<section> · <date>]`, its source and that source's date.
- `was X until <date>` records a superseded value; `CONFLICT:` marks two current statements that
  cannot both be true, with both sources, for a person to settle.
- Every page yields to the owners it cites, and the wiki can lag them: re-open the source of any
  fact the task depends on before acting on it.
- Built and refreshed with the `repo-wiki` skill; `wiki.json` records the sources and the commit it
  was built from.
"""


def cmd_index(repo: Path, title: str) -> None:
    root = repo / WIKI_DIR
    lines = [INDEX_HEAD.format(title=title)]
    folders = sorted({p.parent for p in pages(repo)})
    for folder in folders:
        name = "General" if folder == root else folder.name.replace("-", " ").capitalize()
        lines.append(f"## {name}\n")
        for page in sorted(p for p in pages(repo) if p.parent == folder):
            match = re.search(r"^description:\s*(.+)$", page.read_text(), re.M)
            description = match.group(1).strip().strip('"') if match else ""
            lines.append(f"[[{page.stem}]] — {description}")
        lines.append("")
    (root / "_index.md").write_text("\n".join(lines))
    print(f"_index.md: {len(pages(repo))} entries in {len(folders)} groups")


def cmd_stamp(repo: Path, at: str | None, full: bool) -> None:
    path = repo / WIKI_DIR / "wiki.json"
    config = load_config(repo)
    if not at:
        sys.exit("stamp needs --at <commit>: the commit HEAD pointed at before the sources were read")
    sha = git(repo, "rev-parse", "--verify", f"{at}^{{commit}}").strip()
    if subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, "HEAD"]).returncode:
        sys.exit(f"{sha[:10]} is not an ancestor of HEAD")
    if full:
        config["full_build"] = sha
    elif not config.get("full_build"):
        sys.exit("wiki.json has no full_build; a full build ends with stamp --full --at <commit>")
    config["built_from"] = sha
    path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    print(f"built_from = {sha}" + (" (full build)" if full else ""))


def resolve_repo(repo: Path | None) -> Path:
    return (repo or Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())).resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["sources", "changed", "due", "gather", "plan", "index", "check", "stamp"])
    parser.add_argument("slugs", nargs="*", help="gather: topic headings to collect")
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--batches", type=int, metavar="KB", help="sources: pack into batches of KB")
    parser.add_argument("--out", type=Path, help="sources: batch list folder; plan: writer input folder")
    parser.add_argument("--extracts", type=Path, help="gather, plan: folder of extract files")
    parser.add_argument("--plan", type=Path, help="plan: the page plan file")
    parser.add_argument("--title", help="index: repository name for the heading")
    parser.add_argument("--at", metavar="COMMIT", help="stamp: the commit the sources were read at")
    parser.add_argument("--full", action="store_true", help="stamp: this was a build from every source")
    args = parser.parse_args()
    if args.command == "gather":
        print(gather(args.extracts, set(args.slugs)))
        return 0
    if args.command == "plan":
        return cmd_plan(args.plan, args.extracts, args.out)
    if args.command == "due":
        try:
            return cmd_due(resolve_repo(args.repo))
        except (SystemExit, subprocess.CalledProcessError, OSError, ValueError, KeyError) as error:
            print(f"due: cannot tell: {error}", file=sys.stderr)
            return 2
    repo = resolve_repo(args.repo)
    if args.command == "sources":
        cmd_sources(repo, args.batches, args.out)
    elif args.command == "changed":
        cmd_changed(repo)
    elif args.command == "index":
        cmd_index(repo, args.title or repo.name)
    elif args.command == "check":
        return cmd_check(repo)
    else:
        cmd_stamp(repo, args.at, args.full)
    return 0


if __name__ == "__main__":
    sys.exit(main())
