// auditLineBreaks(root, opts) -> findings[]. Self-contained; runs in the page (page.evaluate).
// Audits every text block: the nearest box (block, flex or grid item, cell, button) around each text
// run, whatever its tag. Findings by issue:
//   mid-word         error: a word split across lines. A CJK split is an error only in text of up to
//                    three lines, where phrase segmentation applies; in longer prose, where some are
//                    legal, it is advisory.
//   orphan           error: a one-word English last line, or a CJK last line of one glyph or of up to
//                    three glyphs filling under a third of the line.
//   short-last-line  advisory: any other last line under a quarter of the line.
//   near-fit         error from 768 px up, advisory below: two-line text under 24 em that fits one
//                    line with at most a fifth more width; shorten its copy or widen its box. Table cells (the table owns
//                    their width) and display type (twice the root size, where a stacked heading is a
//                    layout choice) are exempt.
function auditLineBreaks(root = document.body, opts = {}) {
  const o = { shortRatio: 0.25, cjkTailGlyphs: 3, cjkTailRatio: 1 / 3, shortTextLines: 3, nearFitRatio: 1.2, nearFitEm: 24, nearFitViewport: 768, ...opts };
  const findings = [];
  const SEG = {};
  const seg = (lang) => SEG[lang] ||= new Intl.Segmenter(lang, { granularity: 'word' });
  const cjk = /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]/;
  const OPAQUE = 'code,kbd,samp,pre,.url,.path,.hash';
  const cssPath = (el) => {
    const parts = [];
    for (; el && el.nodeType === 1 && el !== document.documentElement; el = el.parentElement) {
      if (el.id) { parts.unshift(`${el.localName}#${CSS.escape(el.id)}`); break; }
      let s = el.localName;
      const sib = el.parentElement && [...el.parentElement.children].filter(c => c.localName === el.localName);
      if (sib && sib.length > 1) s += `:nth-of-type(${sib.indexOf(el) + 1})`;
      parts.unshift(s);
    }
    return parts.join('>');
  };
  // the box that lays out a text run: skip inline, inline-block and contents wrappers
  const boxOf = (el) => {
    while (el && el !== root && /^(inline|inline-block|contents)$/.test(getComputedStyle(el).display)) el = el.parentElement;
    return el;
  };
  const blocks = new Map();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n; (n = walker.nextNode());) {
    const pe = n.parentElement;
    if (!n.data.trim() || !pe || pe.closest('script,style,noscript,svg,template')) continue;
    const box = boxOf(pe);
    if (!blocks.has(box)) blocks.set(box, []);
    blocks.get(box).push(n);
  }
  for (const [el, nodes] of blocks) {
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || !el.getClientRects().length) continue;
    if (cs.writingMode !== 'horizontal-tb') continue; // vertical text out of scope
    // 1. per-character rects, DOM order, skipping nested targets and non-rendered text
    const chars = [];
    for (const n of nodes) {
      if (getComputedStyle(n.parentElement).visibility === 'hidden') continue;
      const r = document.createRange();
      const t = n.data;
      for (let i = 0; i < t.length;) {
        const len = (t.codePointAt(i) > 0xFFFF) ? 2 : 1; // keep surrogate pairs whole
        r.setStart(n, i); r.setEnd(n, i + len);
        const rc = [...r.getClientRects()].find(x => x.width > 0 && x.height > 0);
        chars.push({ ch: t.slice(i, i + len), rc: rc || null, node: n });
        i += len;
      }
    }
    const vis = chars.filter(c => c.rc && c.ch.trim());
    if (vis.length < 2) continue;
    // 2. group into lines: a new line starts when the glyph's vertical centre leaves the current line band
    let line = 0, top = vis[0].rc.top, bot = vis[0].rc.bottom;
    for (const c of vis) {
      const cy = (c.rc.top + c.rc.bottom) / 2;
      if (cy > bot) { line++; top = c.rc.top; bot = c.rc.bottom; }
      else { top = Math.min(top, c.rc.top); bot = Math.max(bot, c.rc.bottom); }
      c.line = line;
    }
    // whitespace inherits the line of the preceding visible glyph (collapsed/trailing spaces have no box)
    let cur;
    for (const c of chars) { if (c.line !== undefined) cur = c.line; else if (c.rc && cur !== undefined) c.line = cur; }
    const nLines = line + 1;
    if (nLines < 2) continue;
    const lines = Array.from({ length: nLines }, () => ({ l: Infinity, r: -Infinity, txt: '' }));
    for (const c of chars) if (c.rc && c.line !== undefined) {
      const L = lines[c.line]; L.l = Math.min(L.l, c.rc.left); L.r = Math.max(L.r, c.rc.right); L.txt += c.ch;
    }
    const box = el.getBoundingClientRect();
    const avail = box.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    const widest = Math.max(...lines.map(L => L.r - L.l));
    // inline-size shrink-wrapped boxes (buttons, floats): compare against the widest line, not the box
    const ratio = +((lines[nLines - 1].r - lines[nLines - 1].l) / Math.max(widest, 1)).toFixed(2);
    const ratioBox = +((lines[nLines - 1].r - lines[nLines - 1].l) / Math.max(avail, 1)).toFixed(2);
    const lastRatio = Math.min(ratio, ratioBox);
    const text = chars.map(c => c.ch).join('').replace(/\s+/g, ' ').trim();
    const lang = el.closest('[lang]')?.lang || document.documentElement.lang || 'en';
    const base = { cjk: cjk.test(text), selector: cssPath(el), text: text.slice(0, 80), lines: nLines, lastLineRatio: lastRatio,
      lastLine: lines[nLines - 1].txt.trim() };
    // 3. mid-word: adjacent glyphs (no whitespace between) on different lines inside one word-like segment
    const full = chars.map(c => c.ch).join('');
    const segs = [...seg(lang).segment(full)];
    const segOf = new Int32Array(full.length);
    segs.forEach((s, k) => { for (let j = 0; j < s.segment.length; j++) segOf[s.index + j] = k; });
    let off = 0; const offs = chars.map(c => { const v = off; off += c.ch.length; return v; });
    const mid = new Set();
    for (let i = 0; i + 1 < chars.length; i++) {
      const a = chars[i], b = chars[i + 1];
      // glyphs from different text nodes belong to different elements (table cells, chart ticks)
      if (!a.rc || !b.rc || a.node !== b.node || a.line === undefined || b.line === undefined || a.line === b.line) continue;
      if (!a.ch.trim() || !b.ch.trim() || a.ch === '\u00ad' || a.ch === '-' ) continue;
      if (a.node.parentElement.closest(OPAQUE)) continue; // code, URLs and paths may break anywhere
      const sa = segOf[offs[i]];
      if (sa === segOf[offs[i + 1]] && segs[sa].isWordLike) mid.add(segs[sa].segment);
    }
    const shortText = nLines <= o.shortTextLines;
    for (const w of mid) findings.push({ ...base, issue: 'mid-word', severity: cjk.test(w) && !shortText ? 'advisory' : 'error', word: w });
    // 4. last line: orphan (one word / a CJK tail / punctuation only) or short-last-line
    const wordsOf = (t) => [...seg(lang).segment(t.trim())].filter(s => s.isWordLike);
    const last = lines[nLines - 1].txt.trim();
    const words = wordsOf(last);
    const glyphs = [...last].filter(ch => !/[\s\p{P}\u200b\u2060]/u.test(ch));
    const isCjk = cjk.test(last);
    // a box so narrow that the previous line also holds one word has nothing to rebalance
    const tooNarrow = !isCjk && wordsOf(lines[nLines - 2].txt).length <= 1;
    const cjkTail = glyphs.length <= 1 || (glyphs.length <= o.cjkTailGlyphs && lastRatio < o.cjkTailRatio);
    const orphan = glyphs.length === 0 || (isCjk ? cjkTail : words.length <= 1 && !tooNarrow);
    if (orphan) findings.push({ ...base, issue: 'orphan', severity: 'error' });
    else if (lastRatio < o.shortRatio) findings.push({ ...base, issue: 'short-last-line', severity: 'advisory' });
    // 5. near-fit: measure the one-line width in place, then restore
    const display = parseFloat(cs.fontSize) >= 2 * parseFloat(getComputedStyle(document.documentElement).fontSize);
    if (nLines === 2 && cs.display !== 'table-cell' && !display) {
      const old = el.style.cssText;
      el.style.cssText += ';white-space:nowrap;max-width:none;flex-shrink:0;width:max-content';
      const need = el.getBoundingClientRect().width;
      el.style.cssText = old;
      const widen = +(need / box.width).toFixed(2);
      if (widen <= o.nearFitRatio && need <= o.nearFitEm * parseFloat(cs.fontSize)) findings.push({ ...base, issue: 'near-fit', widen,
        severity: innerWidth >= o.nearFitViewport ? 'error' : 'advisory' });
    }
  }
  return findings;
}
if (typeof module !== 'undefined') module.exports = auditLineBreaks;
