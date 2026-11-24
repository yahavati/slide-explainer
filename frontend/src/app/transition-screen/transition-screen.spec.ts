import { TestBed } from '@angular/core/testing';

import { DeckMap } from '../models';
import { Step } from '../steps';
import { TransitionScreen } from './transition-screen';

const MAP: DeckMap = {
  deck_title: 'Planning',
  main_topic: '',
  audience_level: 'intro',
  sections: [{ title: 'Heuristics', first_slide: 3, last_slide: 5, summary: '' }],
  key_concepts: [],
  slide_roles: {},
  depends_on: {},
};

const SECTION: Step = {
  kind: 'section',
  key: 'section-3',
  transition: {
    before_slide: 3,
    kind: 'new_section',
    text: 'Now we estimate distances.',
    closes_section: 'Basics',
    opens_section: 'Heuristics',
    return_to_slide: null,
  },
};

describe('TransitionScreen', () => {
  function create(step: Step) {
    const fixture = TestBed.createComponent(TransitionScreen);
    fixture.componentRef.setInput('step', step);
    fixture.componentRef.setInput('deckMap', MAP);
    fixture.detectChanges();
    return fixture;
  }

  it('a section screen shows what we finished, the new section and the text, in blue', () => {
    const el: HTMLElement = create(SECTION).nativeElement;

    expect(el.querySelector('.eyebrow')?.textContent).toContain('We finished: Basics');
    expect(el.querySelector('h1')?.textContent).toBe('Heuristics');
    expect(el.querySelector('.lead')?.textContent).toBe('Now we estimate distances.');
    expect(el.classList).toContain('accent');
  });

  it('the closing screen has a Summary button that emits summary', () => {
    const fixture = create({ kind: 'end', key: 'end' });
    let asked = false;
    fixture.componentInstance.summary.subscribe(() => (asked = true));

    (fixture.nativeElement.querySelector('button') as HTMLButtonElement).click();

    expect(asked).toBe(true);
  });

  it('the closing screen has a Quiz button that emits quiz', () => {
    const fixture = create({ kind: 'end', key: 'end' });
    let asked = false;
    fixture.componentInstance.quiz.subscribe(() => (asked = true));

    (fixture.nativeElement.querySelectorAll('button')[1] as HTMLButtonElement).click();

    expect(asked).toBe(true);
  });

  it('the opening screen lists the sections, and its button emits next', () => {
    const fixture = create({ kind: 'start', key: 'start' });
    const el: HTMLElement = fixture.nativeElement;
    let pressed = 0;
    fixture.componentInstance.next.subscribe(() => pressed++);

    expect(el.querySelector('h1')?.textContent).toBe('Planning');
    expect(el.querySelector('.sections li')?.textContent).toContain('Heuristics');
    expect(el.classList).not.toContain('accent');
    el.querySelector('button')?.click();
    expect(pressed).toBe(1);
  });
});
