import { TestBed } from '@angular/core/testing';

import { DeckMap } from '../models';
import { ContentsDrawer } from './contents-drawer';

const MAP: DeckMap = {
  deck_title: 'Planning',
  main_topic: '',
  audience_level: 'intro',
  sections: [
    { title: 'Basics', first_slide: 1, last_slide: 2, summary: '' },
    { title: 'Heuristics', first_slide: 3, last_slide: 3, summary: '' },
  ],
  key_concepts: [],
  slide_roles: {},
  depends_on: {},
};

describe('ContentsDrawer', () => {
  function create(current: number) {
    const fixture = TestBed.createComponent(ContentsDrawer);
    fixture.componentRef.setInput('deckMap', MAP);
    fixture.componentRef.setInput('explanations', [
      { slide_index: 1, title: 'What is planning', explanation: '', key_points: [], terms: {} },
      { slide_index: 3, title: 'hmax', explanation: '', key_points: [], terms: {} },
    ]);
    fixture.componentRef.setInput('current', current);
    fixture.detectChanges();
    return fixture;
  }

  it('lists sections with their slides and titles, and marks the current slide', () => {
    const el: HTMLElement = create(3).nativeElement;
    const items = [...el.querySelectorAll('li button')].map((b) => b.textContent?.trim());

    expect([...el.querySelectorAll('h3')].map((h) => h.textContent)).toEqual(['Basics', 'Heuristics']);
    expect(items).toEqual(['1What is planning', '2Slide 2', '3hmax']); // no title -> "Slide 2"
    const current = el.querySelector('li button.current');
    expect(current?.textContent).toContain('hmax');
    expect(current?.getAttribute('aria-current')).toBe('page');
  });

  it('clicking a slide emits its number; ✕ emits close', () => {
    const fixture = create(1);
    const el: HTMLElement = fixture.nativeElement;
    const picked: number[] = [];
    let closed = 0;
    fixture.componentInstance.pick.subscribe((n) => picked.push(n));
    fixture.componentInstance.close.subscribe(() => closed++);

    (el.querySelectorAll('li button')[1] as HTMLButtonElement).click();
    el.querySelector<HTMLButtonElement>('.x')?.click();

    expect(picked).toEqual([2]);
    expect(closed).toBe(1);
  });
});
