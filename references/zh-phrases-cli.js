// Static HTML builds: JSON array of strings on stdin -> JSON array of phrase arrays on stdout.
// Join each array with <wbr> and render the element with word-break: keep-all.
import { readFileSync } from 'node:fs';
import { zhPhrases } from './zh-phrases.js';

const texts = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(texts.map((t) => zhPhrases(t).split('\u200b'))));
