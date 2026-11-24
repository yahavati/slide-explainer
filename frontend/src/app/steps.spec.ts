import { Deck, Slide, Transition, TransitionKind } from './models';
import { buildSteps } from './steps';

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

function transition(before_slide: number, kind: TransitionKind): Transition {
  return {
    before_slide,
    kind,
    text: kind,
    closes_section: null,
    opens_section: null,
    return_to_slide: null,
  };
}

const DECK: Deck = {
  deck_map: {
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
  },
  slides: [slide(1), slide(2), slide(3)],
  explanations: [],
  transitions: [
    transition(1, 'deck_intro'),
    transition(2, 'continue'),
    transition(3, 'new_section'),
    transition(4, 'deck_outro'),
  ],
  summary: '',
  quiz: [],
};

describe('buildSteps', () => {
  it('orders the screens: opening, slides, a section screen before a new section, closing', () => {
    const steps = buildSteps(DECK);

    expect(steps.map((s) => s.key)).toEqual([
      'start',
      'slide-1',
      'slide-2',
      'section-3',
      'slide-3',
      'end',
    ]);
    expect(steps[0].kind === 'start' && steps[0].transition?.text).toBe('deck_intro');
    expect(steps[3].kind === 'section' && steps[3].section?.title).toBe('Heuristics');
    expect(steps[5].kind === 'end' && steps[5].transition?.text).toBe('deck_outro');
  });

  it('a slide with several step images gets one screen per image', () => {
    const walk = { ...slide(2), step_image_paths: ['pages/a.png', 'pages/b.png', 'pages/c.png'] };
    const steps = buildSteps({ ...DECK, slides: [slide(1), walk, slide(3)], transitions: [] });

    expect(steps.map((s) => s.key)).toEqual([
      'start',
      'slide-1',
      'slide-2',
      'slide-2-2',
      'slide-2-3',
      'slide-3',
      'end',
    ]);
    const third = steps[4];
    expect(third.kind === 'slide' && [third.image, third.stepNo, third.stepCount]).toEqual([
      'pages/c.png',
      3,
      3,
    ]);
    const plain = steps[1];
    expect(plain.kind === 'slide' && [plain.image, plain.stepCount]).toEqual(['pages/page_001.png', 1]);
  });

  it('still has opening and closing screens when the deck has no transitions', () => {
    const steps = buildSteps({ ...DECK, transitions: [] });

    expect(steps.map((s) => s.key)).toEqual(['start', 'slide-1', 'slide-2', 'slide-3', 'end']);
  });
});
