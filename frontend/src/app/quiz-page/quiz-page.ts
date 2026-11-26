import { httpResource } from '@angular/common/http';
import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { ApiService } from '../api.service';
import { DeckTabs } from '../deck-tabs/deck-tabs';
import { textDirection } from '../direction';
import { errorStatus } from '../load-error';
import { MarkdownText } from '../markdown-text/markdown-text';
import { Deck } from '../models';
import { Labels } from '../ui-text';

/**
 * Practice questions, one at a time. The answers live in signals here, not in the URL:
 * they last while the page is open (source slides open in a new tab, so nothing is lost).
 */
@Component({
  selector: 'app-quiz-page',
  imports: [DeckTabs, MarkdownText, RouterLink],
  templateUrl: './quiz-page.html',
  host: { '[attr.dir]': 'dir()' }, // 'rtl' for a Hebrew deck
  providers: [Labels], // one Labels for this page and everything inside it
  styleUrl: './quiz-page.css',
})
export class QuizPage {
  readonly id = input.required<string>(); // :id from the URL

  private readonly api = inject(ApiService);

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
  protected readonly quiz = computed(() => this.loaded()?.quiz ?? []);

  /** This round's questions (indexes into quiz): all of them, or only the wrong ones. */
  protected readonly order = signal<number[] | null>(null); // null = all, in order
  protected readonly round = computed(() => this.order() ?? this.quiz().map((_, i) => i));
  protected readonly pos = signal(0); // position in the round; past the end = score screen
  protected readonly picks = signal<Record<number, number>>({}); // question -> chosen option

  protected readonly qi = computed(() => this.round()[this.pos()]); // undefined at the end
  protected readonly picked = computed(() => {
    const i = this.qi();
    return i === undefined ? undefined : this.picks()[i]; // the option chosen, if any
  });
  protected readonly score = computed(
    () => this.quiz().filter((q, i) => this.picks()[i] === q.answer_index).length,
  );
  protected readonly wrong = computed(() =>
    this.quiz().flatMap((q, i) => (this.picks()[i] !== q.answer_index ? [i] : [])),
  );

  protected choose(option: number): void {
    const i = this.qi();
    if (i === undefined || this.picked() !== undefined) return; // one answer per question
    this.picks.update((p) => ({ ...p, [i]: option }));
  }

  protected nextQuestion(): void {
    this.pos.update((p) => p + 1);
  }

  protected retryWrong(): void {
    const wrong = this.wrong();
    // forget those answers, then play only them
    this.picks.update((p) =>
      Object.fromEntries(Object.entries(p).filter(([i]) => !wrong.includes(Number(i)))),
    );
    this.order.set(wrong);
    this.pos.set(0);
  }

  protected restart(): void {
    this.picks.set({});
    this.order.set(null);
    this.pos.set(0);
  }
}
