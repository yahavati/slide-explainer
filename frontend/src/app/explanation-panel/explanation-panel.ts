import { Component, computed, input, output } from '@angular/core';

import { SlideExplanation, Transition } from '../models';

/** The text beside the slide: transition line, title, explanation, key points, terms. */
@Component({
  selector: 'app-explanation-panel',
  templateUrl: './explanation-panel.html',
  styleUrl: './explanation-panel.css',
})
export class ExplanationPanel {
  // Inputs: values the parent (PresentationPage) gives this component.
  readonly slideNumber = input.required<number>();
  readonly explanation = input<SlideExplanation | undefined>();
  readonly transition = input<Transition | undefined>();
  readonly step = input(1); // which step image is on screen (1-based)

  // Output: a message to the parent, "go to this slide" (the parent knows how to navigate).
  readonly goTo = output<number>();

  /** The explanation split into paragraphs at blank lines. */
  protected readonly paragraphs = computed(() => this.split(this.explanation()?.explanation ?? ''));

  /** Text -> paragraphs at blank lines (single line breaks stay, see white-space in the CSS). */
  protected split(text: string): string[] {
    return text.split(/\n\s*\n/).filter((p) => p.trim());
  }

  /** The note for the step image on screen, if the explainer wrote step notes. */
  protected readonly stepNote = computed(() => this.explanation()?.step_notes?.[this.step() - 1]);
  protected readonly stepCount = computed(() => this.explanation()?.step_notes?.length ?? 0);

  /** {"hmax": "..."} -> [["hmax", "..."]], like Python's dict.items(). */
  protected readonly terms = computed(() => Object.entries(this.explanation()?.terms ?? {}));
}
