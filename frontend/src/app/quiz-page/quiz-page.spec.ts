import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { RESULTS_BASE } from '../api.service';
import { Deck, QuizQuestion } from '../models';
import { QuizPage } from './quiz-page';

function question(n: number, answer: number): QuizQuestion {
  return {
    question: `Question ${n}?`,
    options: ['a', 'b', 'c', 'd'],
    answer_index: answer,
    source_slides: [n, n + 1],
    explanation: `Because ${n}.`,
  };
}

const QUIZ = [question(1, 0), question(2, 1)];

describe('QuizPage', () => {
  async function open(quiz: QuizQuestion[] = QUIZ) {
    TestBed.configureTestingModule({
      imports: [QuizPage],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    const fixture = TestBed.createComponent(QuizPage);
    fixture.componentRef.setInput('id', 'abc');
    fixture.detectChanges();
    const deck = { quiz } as unknown as Deck; // only the field this page reads
    TestBed.inject(HttpTestingController).expectOne(`${RESULTS_BASE}/abc/deck.json`).flush(deck);
    await fixture.whenStable();
    return fixture;
  }

  /** Click a button by CSS selector (nth match), then update the screen. */
  function click(fixture: ComponentFixture<QuizPage>, selector: string, nth = 0): void {
    (fixture.nativeElement.querySelectorAll(selector)[nth] as HTMLButtonElement).click();
    fixture.detectChanges();
  }

  it('shows the first question with four options', async () => {
    const el: HTMLElement = (await open()).nativeElement;

    expect(el.querySelector('.progress')?.textContent).toContain('Question 1 of 2');
    expect(el.querySelector('.question')?.textContent).toContain('Question 1?');
    expect(el.querySelectorAll('.option').length).toBe(4);
    expect(el.querySelector('.feedback')).toBeNull();
  });

  it('a wrong pick: red pick, green answer, locked, explanation and sources', async () => {
    const fixture = await open();
    click(fixture, '.option', 2); // the answer is 0
    const el: HTMLElement = fixture.nativeElement;
    const options = el.querySelectorAll<HTMLButtonElement>('.option');

    expect(options[2].classList).toContain('wrong');
    expect(options[0].classList).toContain('right');
    expect([...options].every((b) => b.disabled)).toBe(true);
    expect(el.querySelector('.verdict')?.textContent).toContain('Not quite');
    expect(el.querySelector('.feedback')?.textContent).toContain('Because 1.');
    expect(el.querySelector('.sources a')?.getAttribute('href')).toBe('/deck/abc/slide-1');
  });

  it('after the last question, shows the score', async () => {
    const fixture = await open();
    click(fixture, '.option', 0); // right
    click(fixture, '.feedback button');
    click(fixture, '.option', 0); // wrong (answer is 1)
    click(fixture, '.feedback button');

    expect(fixture.nativeElement.querySelector('.score')?.textContent).toBe('1 / 2');
  });

  it('"Try the wrong ones again" plays only those, and the score goes up', async () => {
    const fixture = await open();
    click(fixture, '.option', 0);
    click(fixture, '.feedback button');
    click(fixture, '.option', 0);
    click(fixture, '.feedback button');
    click(fixture, '.actions .primary'); // retry the wrong one
    const el: HTMLElement = fixture.nativeElement;

    expect(el.querySelector('.progress')?.textContent).toContain('Question 1 of 1');
    expect(el.querySelector('.question')?.textContent).toContain('Question 2?');

    click(fixture, '.option', 1); // right this time
    click(fixture, '.feedback button');

    expect(el.querySelector('.score')?.textContent).toBe('2 / 2');
  });

  it('a deck without a quiz says so', async () => {
    const el: HTMLElement = (await open([])).nativeElement;

    expect(el.textContent).toContain('no quiz');
  });
});
