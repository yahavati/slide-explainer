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

  it('an English deck explained in Hebrew is right-to-left: the explanations decide', () => {
    const slides = 'Informed search uses a heuristic to estimate the distance to the goal';
    expect(textDirection(deck(slides, 'חיפוש מיודע משתמש בהיוריסטיקה'))).toBe('rtl');
  });

  it('a Hebrew deck explained in English is left-to-right', () => {
    const slides = 'חיפוש מיודע משתמש בפונקציה היוריסטית כדי להעריך את המרחק אל המטרה';
    expect(textDirection(deck(slides, 'Informed search uses a heuristic'))).toBe('ltr');
  });

  it('with no explanations, the slides decide', () => {
    expect(textDirection(deck('חיפוש מיודע'))).toBe('rtl');
    expect(textDirection(deck('Informed search'))).toBe('ltr');
  });

  it('no deck, or no letters, is left-to-right', () => {
    expect(textDirection(undefined)).toBe('ltr');
    expect(textDirection(deck('1 2 3'))).toBe('ltr');
  });
});
