import { httpResource } from '@angular/common/http';
import { Component, inject, input } from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../api.service';
import { DeckTabs } from '../deck-tabs/deck-tabs';
import { MarkdownText } from '../markdown-text/markdown-text';
import { Deck } from '../models';

/** The connected summary of the whole deck, by section; "slide N" links back to the slide. */
@Component({
  selector: 'app-summary-page',
  imports: [DeckTabs, MarkdownText, RouterLink],
  templateUrl: './summary-page.html',
  styleUrl: './summary-page.css',
})
export class SummaryPage {
  readonly id = input.required<string>(); // :id from the URL

  private readonly api = inject(ApiService);
  private readonly router = inject(Router);

  /** Its own download of the deck, so this page also works when opened directly. */
  protected readonly deck = httpResource<Deck>(() => this.api.deckUrl(this.id()));

  protected goToSlide(n: number): void {
    this.router.navigate(['/deck', this.id(), `slide-${n}`]);
  }
}
