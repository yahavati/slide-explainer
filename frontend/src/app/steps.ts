import { Deck, Section, Slide, Transition } from './models';

/** One screen of the presentation. `key` is its part of the URL: /deck/<id>/<key>. */
export type Step =
  | { kind: 'start'; key: string; transition?: Transition }
  | { kind: 'section'; key: string; transition: Transition; section?: Section }
  | { kind: 'slide'; key: string; slide: Slide }
  | { kind: 'end'; key: string; transition?: Transition };

/** Screen order: opening, the slides (a section screen before each new section), closing. */
export function buildSteps(deck: Deck): Step[] {
  const before = new Map(deck.transitions.map((t) => [t.before_slide, t]));
  const byKind = (kind: string) => deck.transitions.find((t) => t.kind === kind);

  const steps: Step[] = [{ kind: 'start', key: 'start', transition: byKind('deck_intro') }];
  for (const slide of deck.slides) {
    const t = before.get(slide.index);
    if (t?.kind === 'new_section') {
      const section = deck.deck_map.sections.find((s) => s.first_slide === slide.index);
      steps.push({ kind: 'section', key: `section-${slide.index}`, transition: t, section });
    }
    steps.push({ kind: 'slide', key: `slide-${slide.index}`, slide });
  }
  steps.push({ kind: 'end', key: 'end', transition: byKind('deck_outro') });
  return steps;
}
