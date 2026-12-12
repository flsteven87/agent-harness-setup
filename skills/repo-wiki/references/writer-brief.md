# Writer brief

You write a set of pages for a repository's knowledge wiki under `<repo>/docs/wiki/`. Your task
message names the repository, your input file, the page plan and the conflicts file. Other writers
write other pages at the same time: write ONLY your assigned pages and touch nothing else.

Read first, in full:
1. The page contract in `~/.agents/skills/repo-wiki/SKILL.md` ("Page contract").
2. The page plan: every page in the wiki (folder, slug, scope). Link to any of them with `[[slug]]`.
3. Your input file: your pages and the extracted facts for them, each with `[src: …]`.
   Extractors make mistakes.
4. The conflicts file: grep it for your topics.
5. The repository's knowledge or documentation policy when one exists: owner documents govern;
   ADRs, research, audits and benchmarks are rationale or evidence.

For each page:
- Keep only facts that serve the page's scope. Re-open the cited passage (grep the source for the
  value or phrase, read around it) for every value, date, limit, decision and conflict you keep;
  fix or drop what the source does not support. Facts that agree across sources become one line
  citing each.
- Resolve time: a later owner statement supersedes an earlier one (`was X until <date>`); research
  that disagrees with a current owner is context, not a conflict. Mark `CONFLICT:` only when two
  current statements cannot both be true.
- Read sources at the committed state (`git show HEAD:<path>` when the working tree differs), since
  uncommitted edits by other sessions are not yet the repository's truth.
- Facts come only from the repository's tracked documents.
- Structure: frontmatter (`name` = slug, `description` = what it covers and when to read it), a
  one-to-three-line summary, then `##` sections such as Current rules, Decisions and reasons,
  Numbers and limits, History, Conflicts, Related. Plain statements, under 100 KB.
- Path: `<repo>/docs/wiki/<folder>/<slug>.md`. Citation paths are repository-relative.
- When the repository's documentation policy names a checker or limits (line budgets, heading
  rules), your pages pass them too; dates then go in fact lines and citations, never in headings.

Finish: run `python3 ~/.agents/skills/repo-wiki/scripts/wiki.py check --repo <repo>` and fix every
problem on YOUR pages (other pages' problems and missing `_index.md` entries belong to the
organizer). Reply with one line per page: `slug: N facts, M conflicts`.
