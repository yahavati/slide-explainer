import { Deck } from './models';

export type Direction = 'ltr' | 'rtl';

const HEBREW = /[֐-׿]/g; // the Hebrew block of Unicode (letters and vowel marks)
const LATIN = /[A-Za-z]/g;
const LETTER = /[A-Za-z֐-׿]/; // any letter we count (no g: test() only asks "is there one")

/**
 * 'rtl' when most letters in the explanations are Hebrew, else 'ltr'. The explanations decide
 * (they can be in another language than the slides); the slides only when there are no
 * explanations. Code, not a model.
 */
export function textDirection(deck: Deck | undefined): Direction {
  if (!deck) return 'ltr';
  const explained = (deck.explanations ?? []).map((e) => e.explanation).join('\n');
  const text = LETTER.test(explained)
    ? explained
    : (deck.slides ?? []).map((s) => s.raw_text).join('\n');
  const hebrew = text.match(HEBREW)?.length ?? 0;
  const latin = text.match(LATIN)?.length ?? 0;
  return hebrew > latin ? 'rtl' : 'ltr';
}
