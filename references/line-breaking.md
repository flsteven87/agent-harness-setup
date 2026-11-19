# Line Breaking

Rendered text breaks between words or phrases, and no last line is a sliver: one glyph, or a
few glyphs filling under a third of the line (分數, 成). Where upstream skill snippets differ
(Refero typography, Impeccable harden, design-taste-frontend type), these rules win.

## Done when

After the last edit to rendered text, the sweep prints `LINE-BREAK SWEEP PASS` for every page that
renders it, or each remaining error is an intended break named in the report:

```bash
uv run --no-project --with playwright python ~/.agents/references/line_break_sweep.py <url-or-html-path>...
```

It sweeps 320–1440 px in 20 px steps in the installed Chrome (breaks change every few pixels, so a
few fixed widths miss them), lists each error with the widths it occurs at, and ends on one
verdict line. Serve the page as the user sees it: the project's dev server, or the HTML file itself
for static reports and Artifacts before publishing. Pass `--wait-for <css>` when content renders
after load. During fixes, rerun with `--min`/`--max` around the failing widths, then once in full.

A page that needs a signed-in or interactive state runs the same audit in that browser: inject
`~/.agents/references/audit-line-breaks.js`, call `auditLineBreaks(document.body)` at each width,
and end with `LINE-BREAK: PASS — <route and widths>`. Text with no page to render, such as an
email template or a JSON fixture, ends with `LINE-BREAK: N/A — <why>`; a sweep that cannot run ends
with `LINE-BREAK: UNVERIFIED — <what blocked it>`. A Stop gate (`line_break_gate.py`) asks for one
of these verdicts whenever a session edits markup, style or component files after its last one.

## CSS

```css
html { text-autospace: normal; }
body { overflow-wrap: break-word; }
:lang(zh) { line-break: strict; }
h1, h2, h3, h4, figcaption, button, [role="tab"], .badge, .card-title { text-wrap: balance; }
p, li, dd { text-wrap: pretty; }
:lang(zh) .zh-phrase { word-break: keep-all; }
.num { white-space: nowrap; }
code, kbd, .url, .path, .hash { overflow-wrap: anywhere; }
```

- Set `lang="zh-Hant-TW"` on the document and `lang="en"` on English runs.
- Forced breaks (`word-break: break-all`, `word-break: break-word`, `overflow-wrap: anywhere`)
  belong to opaque strings only. Component libraries put them on copy (Arco and Semi `break-all`,
  Ant Design Typography `break-word`); reset those to `normal`.
- Fix overflow with `min-width: 0` on the flex or grid child holding the text, then
  `minmax(0, 1fr)` tracks, a wider box, or shorter copy.
- `hyphens: auto` is for English long-form with `lang="en"`.

## Chinese text

Browsers break Chinese between any two characters, and `word-break: auto-phrase` ignores `zh`.
Every zh-Hant text run, prose included, passes through `~/.agents/references/zh-phrases.js` at
build time or server render and renders inside `.zh-phrase`; the helper also binds a short final
phrase and the spaces inside a phrase, which removes slivers. Static HTML builds pipe a JSON array
of text runs to `node ~/.agents/references/zh-phrases-cli.js` (after `npm ci` in `~/.agents`),
join each returned phrase list with `<wbr>`, skip runs the page already marks unbreakable, and turn
the space after a number that closes an inline tag (`<b>245</b> 分`) into U+00A0. Prose then
wraps with a ragged right edge; that is the intended trade.

## Copy

- Line ends come from the container: prose has no authored `<br>`.
- Number with unit, currency with amount, dates, versions, ——, and …… stay on one line through
  `white-space: nowrap` or U+2060.
- `near-fit` text, a short heading, label, caption, or list row that wraps but would fit one line
  with a little more width, first gets shorter copy that keeps every fact: a tighter word, a
  dropped filler, the owner's own phrasing. Wording the owner approved verbatim stays as written.
  When no shorter wording keeps the meaning, or the wording is approved, it gets a
  wider box: lift its `max-width` cap, give its card more grid columns, or stack its section at a
  wider breakpoint. Where no layout has the room, as on phones, it breaks between phrases.
- A heading that still ends on a lone word gets rewritten copy.
