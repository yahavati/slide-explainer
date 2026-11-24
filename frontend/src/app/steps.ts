import { Deck, Section, Slide, Transition } from './models';

/** One screen of the presentation. `key` is its part of the URL: /deck/<id>/<key>. */
export type Step =
  | { kind: 'start'; key: string; transition?: Transition }
  | { kind: 'section'; key: string; transition: Transition; section?: Section }
  | {
      kind: 'slide';
      key: string;
      slide: Slide;
      image: string; // the image this step shows
      stepNo: number; // 1-based step of this slide
      stepCount: number; // 1 for a plain slide, more for walkthroughs and key steps
    }
  | { kind: 'end'; key: string; transition?: Transition };

/**
 * Screen order: opening, the slides (a section screen before each new section), closing.
 * A slide with several step images gets one screen per image: slide-27, slide-27-2, ...
 */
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
    // One screen per step image (walkthroughs, key steps); a plain slide has one.
    const images = slide.step_image_paths.length ? slide.step_image_paths : [slide.image_path];
    images.forEach((image, i) => {
      const key = i === 0 ? `slide-${slide.index}` : `slide-${slide.index}-${i + 1}`;
      steps.push({ kind: 'slide', key, slide, image, stepNo: i + 1, stepCount: images.length });
    });
  }
  steps.push({ kind: 'end', key: 'end', transition: byKind('deck_outro') });
  return steps;
}
