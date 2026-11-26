import { httpResource } from '@angular/common/http';
import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../api.service';
import { ContentsDrawer } from '../contents-drawer/contents-drawer';
import { DeckTabs } from '../deck-tabs/deck-tabs';
import { textDirection } from '../direction';
import { errorStatus } from '../load-error';
import { ExplanationPanel } from '../explanation-panel/explanation-panel';
import { Deck } from '../models';
import { buildSteps } from '../steps';
import { TransitionScreen } from '../transition-screen/transition-screen';
import { Labels } from '../ui-text';

/**
 * The main screen. It plays the deck as a list of screens (steps): opening, slides,
 * section screens, closing. A slide screen shows the original slide large with its
 * explanation beside it.
 */
@Component({
  selector: 'app-presentation-page',
  imports: [ContentsDrawer, DeckTabs, ExplanationPanel, RouterLink, TransitionScreen],
  templateUrl: './presentation-page.html',
  providers: [Labels], // one Labels for this page and everything inside it
  styleUrl: './presentation-page.css',
  host: {
    '(document:keydown)': 'onKey($event)', // listen to the keyboard on the whole page
    '[attr.dir]': 'dir()',
  },
})
export class PresentationPage {
  readonly id = input.required<string>(); // :id from the URL
  readonly at = input.required<string>(); // :at from the URL: start, slide-12, section-6, end

  private readonly api = inject(ApiService);
  private readonly router = inject(Router);

  /** Loaded once per job; moving between screens changes only `at`, so no new download. */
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

  protected readonly steps = computed(() => {
    const d = this.loaded();
    return d ? buildSteps(d) : [];
  });
  protected readonly position = computed(() => this.steps().findIndex((s) => s.key === this.at()));
  protected readonly step = computed(() => this.steps()[this.position()]); // undefined: unknown key

  /** The slide number of this screen: the slide itself, or the slide right after a section screen. */
  protected readonly n = computed(() => {
    const s = this.step();
    if (s?.kind === 'slide') return s.slide.index;
    if (s?.kind === 'section') return s.transition.before_slide;
    return 0;
  });

  protected readonly total = computed(() => this.loaded()?.slides.length ?? 0);
  protected readonly explanation = computed(() =>
    this.loaded()?.explanations.find((e) => e.slide_index === this.n()),
  );
  protected readonly transition = computed(() =>
    this.loaded()?.transitions.find((t) => t.before_slide === this.n()),
  );
  protected readonly section = computed(() =>
    this.deck
      .value()
      ?.deck_map.sections.find((s) => s.first_slide <= this.n() && this.n() <= s.last_slide),
  );

  /** Is the ☰ Contents drawer open? */
  protected readonly contentsOpen = signal(false);

  /** Move by screens (-1 back, +1 forward); ignored past the first or last screen. */
  protected move(by: number): void {
    const target = this.steps()[this.position() + by];
    if (target && this.position() >= 0) this.open(target.key);
  }

  protected open(key: string): void {
    this.router.navigate(['/deck', this.id(), key]);
  }

  /** The "return" link in the explanation panel. */
  protected goToSlide(n: number): void {
    this.open(`slide-${n}`);
  }

  /** A slide was clicked in the Contents drawer. */
  protected pickFromContents(n: number): void {
    this.contentsOpen.set(false);
    this.goToSlide(n);
  }

  /** Start ▶ / Continue ▶ / Start again ↺ */
  protected screenButton(): void {
    if (this.step()?.kind === 'end') this.open('start');
    else this.move(1);
  }

  protected onKey(event: KeyboardEvent): void {
    if (event.key === 'Escape') this.contentsOpen.set(false);
    // In Hebrew the deck reads right-to-left, so the left arrow goes forward.
    const [forward, back] =
      this.dir() === 'rtl' ? ['ArrowLeft', 'ArrowRight'] : ['ArrowRight', 'ArrowLeft'];
    if (event.key === forward) this.move(1);
    if (event.key === back) this.move(-1);
  }

  /** [0, 1, ... n-1], for drawing one dot per step. */
  protected range(n: number): number[] {
    return Array.from({ length: n }, (_, i) => i);
  }

  protected imageUrl(path: string): string {
    return this.api.fileUrl(this.id(), path);
  }
}
