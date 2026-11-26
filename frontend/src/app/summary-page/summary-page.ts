import { httpResource } from '@angular/common/http';
import { Component, computed, effect, inject, input } from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../api.service';
import { DeckTabs } from '../deck-tabs/deck-tabs';
import { textDirection } from '../direction';
import { errorStatus } from '../load-error';
import { MarkdownText } from '../markdown-text/markdown-text';
import { Deck } from '../models';
import { Labels } from '../ui-text';

/** The connected summary of the whole deck, by section; "slide N" links back to the slide. */
@Component({
  selector: 'app-summary-page',
  imports: [DeckTabs, MarkdownText, RouterLink],
  templateUrl: './summary-page.html',
  host: { '[attr.dir]': 'dir()' }, // 'rtl' for a Hebrew deck
  providers: [Labels], // one Labels for this page and everything inside it
  styleUrl: './summary-page.css',
})
export class SummaryPage {
  readonly id = input.required<string>(); // :id from the URL

  private readonly api = inject(ApiService);
  private readonly router = inject(Router);

  /** Its own download of the deck, so this page also works when opened directly. */
  protected readonly deck = httpResource<Deck>(() => this.api.deckUrl(this.id()));
  /** 'rtl' for a Hebrew deck: set on this page's tag, so everything inside follows. */
  // value() throws while the request is in an error state; hasValue() is false then
  private readonly loaded = computed(() => (this.deck.hasValue() ? this.deck.value() : undefined));
  protected readonly dir = computed(() => textDirection(this.loaded()));
  protected readonly loadStatus = computed(() => errorStatus(this.deck.error()));
  private readonly labels = inject(Labels);
  protected readonly t = this.labels.t;

  constructor() {
    // an effect runs again whenever a signal it reads changes: here, when the deck arrives
    effect(() => this.labels.dir.set(this.dir()));
  }

  protected goToSlide(n: number): void {
    this.router.navigate(['/deck', this.id(), `slide-${n}`]);
  }
}
