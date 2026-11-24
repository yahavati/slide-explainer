import { TestBed } from '@angular/core/testing';

import { Labels, UI_TEXT } from './ui-text';

describe('UI text', () => {
  it('Hebrew and English have the same labels', () => {
    // The UiText type already enforces this at build time; this guards against `as` casts.
    expect(Object.keys(UI_TEXT.rtl).sort()).toEqual(Object.keys(UI_TEXT.ltr).sort());
  });

  it('Labels follows the direction', () => {
    const labels = TestBed.inject(Labels);

    expect(labels.t().next).toBe('Next');
    labels.dir.set('rtl');
    expect(labels.t().next).toBe('הבא');
    expect(labels.t().stepOf(2, 5)).toBe('שלב 2 מתוך 5');
  });
});
