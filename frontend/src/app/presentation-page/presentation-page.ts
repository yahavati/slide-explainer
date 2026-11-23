import { httpResource } from '@angular/common/http';
import { Component, computed, inject, input, numberAttribute } from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../api.service';
import { ExplanationPanel } from '../explanation-panel/explanation-panel';
import { Deck } from '../models';

/** The main screen: the original slide large, its explanation beside it, one slide at a time. */
@Component({
  selector: 'app-presentation-page',
  imports: [ExplanationPanel, RouterLink],
  templateUrl: './presentation-page.html',
  styleUrl: './presentation-page.css',
  host: { '(document:keydown)': 'onKey($event)' }, // listen to the keyboard on the whole page
})
export class PresentationPage {
  readonly id = input.required<string>(); // :id from the URL
  readonly n = input.required({ transform: numberAttribute }); // :n, "12" -> 12

  private readonly api = inject(ApiService);
  private readonly router = inject(Router);

  /** Loaded once per job; moving between slides changes only n, so no new download. */
  protected readonly deck = httpResource<Deck>(() => this.api.deckUrl(this.id()));

  protected readonly total = computed(() => this.deck.value()?.slides.length ?? 0);
  protected readonly slide = computed(() =>
    this.deck.value()?.slides.find((s) => s.index === this.n()),
  );
  protected readonly explanation = computed(() =>
    this.deck.value()?.explanations.find((e) => e.slide_index === this.n()),
  );
  protected readonly transition = computed(() =>
    this.deck.value()?.transitions.find((t) => t.before_slide === this.n()),
  );
  protected readonly section = computed(() =>
    this.deck
      .value()
      ?.deck_map.sections.find((s) => s.first_slide <= this.n() && this.n() <= s.last_slide),
  );

  /** Change the URL to slide n (ignored outside 1..total). */
  protected go(n: number): void {
    if (n >= 1 && n <= this.total()) {
      this.router.navigate(['/deck', this.id(), 'slide', n]);
    }
  }

  protected onKey(event: KeyboardEvent): void {
    if (event.key === 'ArrowRight') this.go(this.n() + 1);
    if (event.key === 'ArrowLeft') this.go(this.n() - 1);
  }

  protected imageUrl(path: string): string {
    return this.api.fileUrl(this.id(), path);
  }
}
