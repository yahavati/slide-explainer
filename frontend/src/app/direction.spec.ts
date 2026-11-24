import { textDirection } from './direction';
import { Deck } from './models';

function deck(slideText: string, explanation = ''): Deck {
  return {
    slides: [{ raw_text: slideText }],
    explanations: [{ explanation }],
  } as unknown as Deck; // only the fields textDirection reads
}

describe('textDirection', () => {
  it('a Hebrew deck is right-to-left, even with some English terms', () => {
    expect(textDirection(deck('חיפוש מיודע עם היוריסטיקה', 'האלגוריתם A* בוחר'))).toBe('rtl');
  });

  it('an English deck is left-to-right', () => {
    expect(textDirection(deck('Informed search', 'A heuristic estimates'))).toBe('ltr');
  });

  it('no deck, or no letters, is left-to-right', () => {
    expect(textDirection(undefined)).toBe('ltr');
    expect(textDirection(deck('1 2 3'))).toBe('ltr');
  });
});
