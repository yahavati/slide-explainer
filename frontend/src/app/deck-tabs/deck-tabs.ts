import { Component, inject, input } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';

import { Labels } from '../ui-text';

/** Summary · Quiz · Chat links for a deck; the current page's link is highlighted. */
@Component({
  selector: 'app-deck-tabs',
  imports: [RouterLink, RouterLinkActive],
  templateUrl: './deck-tabs.html',
  styleUrl: './deck-tabs.css',
})
export class DeckTabs {
  readonly id = input.required<string>(); // the job id
  protected readonly pages = ['summary', 'quiz', 'chat'] as const;
  protected readonly t = inject(Labels).t;
}
