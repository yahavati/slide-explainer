import { Deck } from './models';

export type Direction = 'ltr' | 'rtl';

const HEBREW = /[֐-׿]/g; // the Hebrew block of Unicode (letters and vowel marks)
const LATIN = /[A-Za-z]/g;

/** 'rtl' when most letters in the slides and explanations are Hebrew, else 'ltr'. Code, not a model. */
export function textDirection(deck: Deck | undefined): Direction {
  if (!deck) return 'ltr';
  const text = [
    ...(deck.slides ?? []).map((s) => s.raw_text),
    ...(deck.explanations ?? []).map((e) => e.explanation),
  ].join('\n');
  const hebrew = text.match(HEBREW)?.length ?? 0;
  const latin = text.match(LATIN)?.length ?? 0;
  return hebrew > latin ? 'rtl' : 'ltr';
}
