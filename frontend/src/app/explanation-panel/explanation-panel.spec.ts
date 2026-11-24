import { TestBed } from '@angular/core/testing';

import { SlideExplanation, Transition } from '../models';
import { ExplanationPanel } from './explanation-panel';

const EXPLANATION: SlideExplanation = {
  slide_index: 5,
  title: 'hmax',
  explanation: 'First paragraph.\n\nSecond paragraph.',
  key_points: ['takes the max'],
  terms: { hmax: 'max of costs' },
};

const RETURN: Transition = {
  before_slide: 5,
  kind: 'return',
  text: 'Back to relaxation.',
  closes_section: null,
  opens_section: null,
  return_to_slide: 2,
};

function render(explanation?: SlideExplanation, transition?: Transition) {
  const fixture = TestBed.createComponent(ExplanationPanel);
  fixture.componentRef.setInput('slideNumber', 5);
  fixture.componentRef.setInput('explanation', explanation);
  fixture.componentRef.setInput('transition', transition);
  fixture.detectChanges();
  return fixture;
}

describe('ExplanationPanel', () => {
  it('shows title, paragraphs, key points and terms', () => {
    const el: HTMLElement = render(EXPLANATION).nativeElement;

    expect(el.querySelector('h2')?.textContent).toContain('hmax');
    expect(el.querySelectorAll('app-markdown:not(li app-markdown) p').length).toBe(2); // 2 paragraphs
    expect(el.querySelector('.bridge')).toBeNull(); // no transition line
    expect(el.querySelector('li')?.textContent).toBe('takes the max');
    expect(el.querySelector('dt')?.textContent).toBe('hmax');
  });

  it('with step notes, shows a small intro and only the note for the step on screen', () => {
    const fixture = render({ ...EXPLANATION, step_notes: ['one', 'two', 'three'] });
    fixture.componentRef.setInput('step', 3);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;

    expect(el.querySelector('.step-label')?.textContent).toBe('Step 3 of 3');
    expect(el.querySelector('.step-note')?.textContent).toContain('three');
    expect(el.querySelector('.step-note')?.textContent).not.toContain('two');
    expect(el.querySelectorAll('.intro p').length).toBe(2); // the explanation is the small intro
  });

  it('a step note with a list shows a paragraph and the list', () => {
    const el: HTMLElement = render({
      ...EXPLANATION,
      step_notes: ['Setup.\n\n- a\n- b'],
    }).nativeElement;

    expect(el.querySelectorAll('.step-note app-markdown p').length).toBe(1);
    expect(el.querySelectorAll('.step-note li').length).toBe(2);
  });

  it('bold in the explanation shows as bold, not as stars', () => {
    const el: HTMLElement = render({
      ...EXPLANATION,
      explanation: 'It is **admissible**.',
    }).nativeElement;

    expect(el.querySelector('strong')?.textContent).toBe('admissible');
    expect(el.textContent).not.toContain('**');
  });

  it('without step notes (older outputs), shows no step box', () => {
    const el: HTMLElement = render(EXPLANATION).nativeElement;

    expect(el.querySelector('.step-note')).toBeNull();
  });

  it('a return line emits the earlier slide number', () => {
    const fixture = render(EXPLANATION, RETURN);
    let target: number | undefined;
    fixture.componentInstance.goTo.subscribe((n) => (target = n));

    (fixture.nativeElement.querySelector('button.link') as HTMLButtonElement).click();

    expect(target).toBe(2);
  });

  it('"slide 2" in the explanation emits 2, like the return link', () => {
    const fixture = render({ ...EXPLANATION, explanation: 'As on slide 2.' });
    let target: number | undefined;
    fixture.componentInstance.goTo.subscribe((n) => (target = n));

    (fixture.nativeElement.querySelector('a.slide-link') as HTMLAnchorElement).click();

    expect(target).toBe(2);
  });

  it('says so when the slide has no explanation', () => {
    expect(render().nativeElement.textContent).toContain('no explanation');
  });
});
