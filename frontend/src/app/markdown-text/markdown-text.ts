import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, input, output } from '@angular/core';

import { parseMarkdown } from '../markdown';

/** Shows Markdown from the agents (explanations, step notes, the summary) as formatted text. */
@Component({
  selector: 'app-markdown',
  imports: [NgTemplateOutlet], // lets the template stamp the #inline piece wherever text appears
  templateUrl: './markdown-text.html',
  styleUrl: './markdown-text.css',
})
export class MarkdownText {
  readonly text = input.required<string>();
  readonly links = input(false); // true: "slide N" is a link (the parent handles `slide`)
  readonly slide = output<number>(); // a slide link was clicked

  protected readonly blocks = computed(() => parseMarkdown(this.text()));
}
