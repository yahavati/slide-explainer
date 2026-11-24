import { Component, input, output } from '@angular/core';

import { DeckMap } from '../models';
import { Step } from '../steps';

/** The full screens between slides: opening, section and closing. */
@Component({
  selector: 'app-transition-screen',
  templateUrl: './transition-screen.html',
  styleUrl: './transition-screen.css',
  host: { '[class.accent]': "step().kind === 'section'" }, // section screens are blue
})
export class TransitionScreen {
  readonly step = input.required<Step>(); // a start, section or end step
  readonly deckMap = input.required<DeckMap>();
  readonly next = output<void>(); // the big button was pressed
  readonly summary = output<void>(); // closing screen: open the summary
  readonly quiz = output<void>(); // closing screen: open the quiz
}
