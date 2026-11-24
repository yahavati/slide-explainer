import { Component, computed, inject, input, output } from '@angular/core';

import { DeckMap, Section, SlideExplanation } from '../models';
import { Labels } from '../ui-text';

/** Table of contents from the deck map: sections and their slides; click a slide to jump. */
@Component({
  selector: 'app-contents-drawer',
  templateUrl: './contents-drawer.html',
  styleUrl: './contents-drawer.css',
})
export class ContentsDrawer {
  protected readonly t = inject(Labels).t; // the labels in the deck's language
  readonly deckMap = input.required<DeckMap>();
  readonly explanations = input.required<SlideExplanation[]>();
  readonly current = input.required<number>(); // slide on screen (0 on opening/closing)
  readonly pick = output<number>(); // a slide was clicked
  readonly close = output<void>();

  /** Slide number -> its title, from the explanations. */
  protected readonly titles = computed(
    () => new Map(this.explanations().map((e) => [e.slide_index, e.title])),
  );

  /** The slide numbers of a section: first..last. */
  protected slides(sec: Section): number[] {
    return Array.from(
      { length: sec.last_slide - sec.first_slide + 1 },
      (_, i) => sec.first_slide + i,
    );
  }
}
