import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';

import { RESULTS_BASE } from '../api.service';
import { Deck } from '../models';
import { SummaryPage } from './summary-page';

const DECK = {
  deck_map: { deck_title: 'Planning', sections: [] },
  summary: '## Part 1: Heuristics\n\nA heuristic estimates the distance (slide 4).',
} as unknown as Deck; // only the fields this page reads

describe('SummaryPage', () => {
  async function open(answer: { deck?: unknown; status?: number } = { deck: DECK }) {
    TestBed.configureTestingModule({
      imports: [SummaryPage],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    const fixture = TestBed.createComponent(SummaryPage);
    fixture.componentRef.setInput('id', 'abc');
    fixture.detectChanges();
    const request = TestBed.inject(HttpTestingController).expectOne(
      `${RESULTS_BASE}/abc/deck.json`,
    );
    if (answer.status) request.flush('', { status: answer.status, statusText: 'Error' });
    else request.flush(answer.deck as object);
    await fixture.whenStable();
    return fixture;
  }

  it('shows the deck title and the summary with its section headings', async () => {
    const el: HTMLElement = (await open()).nativeElement;

    expect(el.querySelector('h1')?.textContent).toBe('Planning');
    expect(el.querySelector('h2')?.textContent).toBe('Part 1: Heuristics');
  });

  it.each([
    [404, 'There is no such deck.'],
    [409, 'still being explained'],
    [500, 'Could not load this deck.'],
  ])('a %i answer explains what went wrong', async (status, message) => {
    const el: HTMLElement = (await open({ status })).nativeElement;
    expect(el.querySelector('.err')?.textContent).toContain(message);
  });

  it('says so when the summary is empty', async () => {
    const el: HTMLElement = (await open({ deck: { ...DECK, summary: '' } })).nativeElement;
    expect(el.textContent).toContain('This deck has no summary');
  });

  it('"slide 4" opens that slide in the presentation', async () => {
    const fixture = await open();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    (fixture.nativeElement.querySelector('a.slide-link') as HTMLAnchorElement).click();

    expect(navigate).toHaveBeenCalledWith(['/deck', 'abc', 'slide-4']);
  });
});
