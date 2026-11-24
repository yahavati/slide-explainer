import { Component, inject, input } from '@angular/core';
import { RouterLink } from '@angular/router';

import { DeckTabs } from '../deck-tabs/deck-tabs';
import { Labels } from '../ui-text';

/** Q&A about the deck. A placeholder until RAG (week 5) is finished. */
@Component({
  selector: 'app-chat-page',
  imports: [DeckTabs, RouterLink],
  templateUrl: './chat-page.html',
  styleUrl: './chat-page.css',
})
export class ChatPage {
  readonly id = input.required<string>(); // :id from the URL
  protected readonly t = inject(Labels).t; // English: this page doesn't load the deck yet
}
