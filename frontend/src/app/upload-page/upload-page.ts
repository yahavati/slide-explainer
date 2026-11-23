import { CurrencyPipe } from '@angular/common';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { switchMap, takeWhile, timer } from 'rxjs';

import { ApiService } from '../api.service';
import { JobStatus } from '../models';

/** Friendly names for the pipeline stages (JobStatus.stage). */
const STAGES: Record<string, string> = {
  uploaded: 'Starting',
  extract: 'Reading the PDF',
  map: 'Mapping the deck',
  route: 'Sorting slide types',
  explain: 'Explaining slides',
  critic: 'Checking explanations',
  revise: 'Fixing explanations',
  transitions: 'Writing transitions',
  summarize: 'Writing the summary',
  quiz: 'Writing the quiz',
  done: 'Done',
};

const POLL_MS = 2000; // how often to ask the server for the job status

/** Upload screen: choose a PDF, start the pipeline, watch its progress. */
@Component({
  selector: 'app-upload-page',
  imports: [CurrencyPipe],
  template: `
    <main class="card">
      <h1>Slide Explainer</h1>
      <p class="intro">
        Upload a lecture PDF. Every slide gets an explanation beside it, plus a summary and a
        quiz.
      </p>

      @if (!job()) {
        <label
          class="drop"
          [class.has-file]="file()"
          (dragover)="$event.preventDefault()"
          (drop)="$event.preventDefault(); pick($event.dataTransfer?.files ?? null)"
        >
          <input type="file" accept=".pdf" hidden (change)="pick($any($event.target).files)" />
          {{ file()?.name ?? 'Drop a PDF here, or click to choose' }}
        </label>
        <button class="primary" (click)="start()" [disabled]="!file()">Explain</button>
      } @else {
        @let j = job()!;
        <p class="stage">{{ stageLabel() }}</p>
        @if (j.total) {
          <progress [value]="j.done" [max]="j.total"></progress>
          <p class="muted">{{ j.done }} / {{ j.total }} slides explained</p>
        }
        <p class="muted">Cost so far: {{ j.cost_usd | currency }}</p>
        @if (j.status === 'done') {
          <p class="ok">Done! The presentation screen comes in the next step.</p>
        }
        @if (j.status === 'failed') {
          <p class="err">Failed: {{ j.error }}</p>
        }
      }

      @if (error()) {
        <p class="err">{{ error() }}</p>
      }
    </main>
  `,
  styleUrl: './upload-page.css',
})
export class UploadPage {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly file = signal<File | null>(null);
  protected readonly job = signal<JobStatus | null>(null);
  protected readonly error = signal<string | null>(null);
  protected readonly stageLabel = computed(() => {
    const stage = this.job()?.stage ?? '';
    return STAGES[stage] ?? stage;
  });

  /** Keep the chosen file if it is a PDF. */
  protected pick(files: FileList | null): void {
    const chosen = files?.[0] ?? null;
    const isPdf = chosen?.name.toLowerCase().endsWith('.pdf') ?? false;
    this.file.set(isPdf ? chosen : null);
    this.error.set(chosen && !isPdf ? 'Please choose a PDF file' : null);
  }

  protected start(): void {
    const file = this.file();
    if (!file) return;
    this.error.set(null);
    this.api.upload(file).subscribe({
      next: (job) => {
        this.job.set(job);
        this.poll(job.job_id);
      },
      error: () => this.error.set('Upload failed. Is the server running (uv run slide-api)?'),
    });
  }

  /** Ask for the status every POLL_MS until the job is done or failed. */
  private poll(jobId: string): void {
    timer(0, POLL_MS)
      .pipe(
        switchMap(() => this.api.job(jobId)), // each tick: ask for the status
        takeWhile((job) => job.status === 'processing', true), // stop after done/failed
        takeUntilDestroyed(this.destroyRef), // stop if the user leaves the page
      )
      .subscribe({
        next: (job) => this.job.set(job),
        error: () => this.error.set('Lost contact with the server. Is it still running?'),
      });
  }
}
