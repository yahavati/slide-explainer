import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';

import { API_BASE } from '../api.service';
import { Deck, Slide } from '../models';
import { PresentationPage } from './presentation-page';

function slide(index: number): Slide {
  return {
    index,
    image_path: `pages/page_00${index}.png`,
    raw_text: '',
    source_pages: [index],
    step_image_paths: [],
    is_walkthrough: false,
    last_page_missing_text: false,
  };
}

const DECK: Deck = {
  deck_map: {
    deck_title: 'Planning',
    main_topic: '',
    audience_level: 'intro',
    sections: [{ title: 'Heuristics', first_slide: 1, last_slide: 3, summary: '' }],
    key_concepts: [],
    slide_roles: {},
    depends_on: {},
  },
  slides: [slide(1), slide(2), slide(3)],
  explanations: [
    { slide_index: 2, title: 'hmax', explanation: 'text', key_points: [], terms: {} },
  ],
  transitions: [
    {
      before_slide: 3,
      kind: 'new_section',
      text: 'Now the heuristics.',
      closes_section: 'Basics',
      opens_section: 'Heuristics',
      return_to_slide: null,
    },
  ],
  summary: '',
  quiz: [],
};

// The screens of DECK: start, slide-1, slide-2, section-3, slide-3, end
describe('PresentationPage', () => {
  async function open(at: string) {
    TestBed.configureTestingModule({
      imports: [PresentationPage],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    const fixture = TestBed.createComponent(PresentationPage);
    fixture.componentRef.setInput('id', 'abc');
    fixture.componentRef.setInput('at', at);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne(`${API_BASE}/jobs/abc/deck`).flush(DECK);
    await fixture.whenStable();
    return fixture;
  }

  it('a slide screen shows the image, explanation, section and counter', async () => {
    const el: HTMLElement = (await open('slide-2')).nativeElement;

    expect(el.querySelector('img')?.getAttribute('src')).toBe(
      `${API_BASE}/jobs/abc/files/pages/page_002.png`,
    );
    expect(el.querySelector('h2')?.textContent).toContain('hmax');
    expect(el.querySelector('.section')?.textContent).toBe('Heuristics');
    expect(el.querySelector('.count')?.textContent?.trim()).toBe('2 / 3');
  });

  it('a section screen replaces the slide, and has no slide counter', async () => {
    const el: HTMLElement = (await open('section-3')).nativeElement;

    expect(el.querySelector('img')).toBeNull();
    expect(el.querySelector('app-transition-screen h1')?.textContent).toBe('Heuristics');
    expect(el.querySelector('.count')?.textContent?.trim()).toBe('');
  });

  it('arrow keys move one screen: back from slide 3 goes to its section screen', async () => {
    const fixture = await open('slide-3');
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }));
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }));

    expect(navigate.mock.calls).toEqual([[['/deck', 'abc', 'section-3']], [['/deck', 'abc', 'end']]]);
    fixture.destroy();
  });

  it('does not move past the closing screen', async () => {
    const fixture = await open('end');
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }));

    expect(navigate).not.toHaveBeenCalled();
    fixture.destroy();
  });

  it('an unknown screen name shows a link to the start', async () => {
    const el: HTMLElement = (await open('slide-99')).nativeElement;

    expect(el.textContent).toContain('No such page');
  });
});
