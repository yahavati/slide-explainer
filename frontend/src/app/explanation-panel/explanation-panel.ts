import { Component, computed, inject, input, output } from '@angular/core';

import { MarkdownText } from '../markdown-text/markdown-text';
import { SlideExplanation, Transition } from '../models';
import { Labels } from '../ui-text';

/** The text beside the slide: transition line, title, explanation, key points, terms. */
@Component({
  selector: 'app-explanation-panel',
  imports: [MarkdownText],
  templateUrl: './explanation-panel.html',
  styleUrl: './explanation-panel.css',
})
export class ExplanationPanel {
  protected readonly ui = inject(Labels).t; // the labels in the deck's language (t = the transition)
  // Inputs: values the parent (PresentationPage) gives this component.
  readonly slideNumber = input.required<number>();
  readonly explanation = input<SlideExplanation | undefined>();
  readonly transition = input<Transition | undefined>();
  readonly step = input(1); // which step image is on screen (1-based)

  // Output: a message to the parent, "go to this slide" (the parent knows how to navigate).
  readonly goTo = output<number>();

  /** The note for the step image on screen, if the explainer wrote step notes. */
  protected readonly stepNote = computed(() => this.explanation()?.step_notes?.[this.step() - 1]);
  protected readonly stepCount = computed(() => this.explanation()?.step_notes?.length ?? 0);

  /** {"hmax": "..."} -> [["hmax", "..."]], like Python's dict.items(). */
  protected readonly terms = computed(() => Object.entries(this.explanation()?.terms ?? {}));
}
