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
  transitions: [],
  summary: '',
  quiz: [],
};

describe('PresentationPage', () => {
  async function open(n: number) {
    TestBed.configureTestingModule({
      imports: [PresentationPage],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    const fixture = TestBed.createComponent(PresentationPage);
    fixture.componentRef.setInput('id', 'abc');
    fixture.componentRef.setInput('n', n);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne(`${API_BASE}/jobs/abc/deck`).flush(DECK);
    await fixture.whenStable();
    return fixture;
  }

  it('shows slide n with its image, explanation, section and counter', async () => {
    const el: HTMLElement = (await open(2)).nativeElement;

    expect(el.querySelector('img')?.getAttribute('src')).toBe(
      `${API_BASE}/jobs/abc/files/pages/page_002.png`,
    );
    expect(el.querySelector('h2')?.textContent).toContain('hmax');
    expect(el.querySelector('.section')?.textContent).toBe('Heuristics');
    expect(el.querySelector('.count')?.textContent).toBe('2 / 3');
  });

  it('arrow keys move between slides, but not past the ends', async () => {
    const fixture = await open(3);
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }));
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' })); // 3 is the last

    expect(navigate).toHaveBeenCalledTimes(1);
    expect(navigate).toHaveBeenCalledWith(['/deck', 'abc', 'slide', 2]);
    fixture.destroy();
  });
});
