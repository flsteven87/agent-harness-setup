// zhPhrases(text) -> text with U+200B at phrase boundaries, for zh-Hant text rendered with
// word-break: keep-all. Run at build time or during server render.
// A boundary needs BudouX and Intl.Segmenter to agree, since each alone splits real words (BudouX
// 儀|表板, Intl.Segmenter 頁|面). It never falls before closing or postfix punctuation, after opening
// or prefix punctuation (1|%, |）, （|, 6–|7), or after a Chinese numeral or determiner (每一|棟).
// A phrase of at most one glyph joins the next one (老|房子), or the previous one before
// punctuation (這麼|多，), and a final phrase under four glyphs joins the previous one, so a last
// line never holds a sliver such as 分數 or 成. Spaces and punctuation inside a phrase are bound.
// Requires `budoux`.
import { loadDefaultTraditionalChineseParser } from 'budoux';

const parser = loadDefaultTraditionalChineseParser();
const words = new Intl.Segmenter('zh-Hant', { granularity: 'word' });
const TAIL_GLYPHS = 4;
const NO_START = /[)\]}\uff09\u3011\u300d\u300f\u3009\u300b\u3001\uff0c\u3002\uff0e\uff1a\uff1b\uff01\uff1f%\uff05\u2030\u00b0\u2103\u2026\u2014\uff5e]/;
const NO_END = /[\u2013(\[{\uff08\u3010\u300c\u300e\u3008\u300a$\uff04\u00a5\uffe5\u20ac\u00a3#\uff03\u3007\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u842c\u5169\u5e7e\u6bcf\u9019\u90a3\u54ea\u7b2c]/;

export function zhPhrases(text) {
  const wordEnds = new Set([...words.segment(text)].map((s) => s.index + s.segment.length));
  const out = [''];
  let end = 0;
  for (const p of parser.parse(text)) {
    end += p.length;
    out[out.length - 1] += p;
    if (wordEnds.has(end) && end < text.length && !NO_START.test(text[end]) && !NO_END.test(text[end - 1])) out.push('');
  }
  const glyphs = (t) => (t.match(/[\p{L}\p{N}]/gu) || []).length;
  for (let i = out.length - 1; i >= 0 && out.length > 1; i--) {
    if (glyphs(out[i]) > 1) continue;
    const back = i === out.length - 1 || /\p{P}\s*$/u.test(out[i]);   // 這麼|多， attaches back
    if (back && i > 0) out.splice(i - 1, 2, out[i - 1] + out[i]);
    else if (i < out.length - 1) out.splice(i, 2, out[i] + out[i + 1]);
  }
  while (out.length > 1 && glyphs(out.at(-1)) < TAIL_GLYPHS) out[out.length - 2] += out.pop();
  // the browser still breaks a phrase at an inner space or after inner punctuation: bind both
  const bind = (p) => p.replace(/(\S) (?=\S)/g, '$1\u00a0').replace(/(\p{P})(?=[^\s\p{P}])/gu, '$1\u2060');
  return out.map(bind).join('\u200b');
}
