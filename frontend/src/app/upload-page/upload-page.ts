import { CurrencyPipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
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

/** What to tell the user when POST /upload fails. */
function uploadError(err: HttpErrorResponse): string {
  if (err.status === 400 && typeof err.error?.detail === 'string') {
    return err.error.detail; // the server's reason: empty, not a PDF, too big, locked
  }
  if (err.status === 0) return 'Could not reach the server. Is it running (uv run slide-api)?';
  return 'Upload failed. Please try again.';
}

const POLL_MS = 2000; // how often to ask the server for the job status

/** Upload screen: choose a PDF, start the pipeline, watch its progress. */
@Component({
  selector: 'app-upload-page',
  imports: [CurrencyPipe, RouterLink],
  templateUrl: './upload-page.html',
  styleUrl: './upload-page.css',
})
export class UploadPage {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly file = signal<File | null>(null);
  protected readonly job = signal<JobStatus | null>(null);
  protected readonly error = signal<string | null>(null);
  // kept apart from job: polling replaces job, and GET /jobs/{id} has no "cached" field
  protected readonly cached = signal(false);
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
        this.cached.set(job.cached);
        this.poll(job.job_id);
      },
      error: (err: HttpErrorResponse) => this.error.set(uploadError(err)),
    });
  }

  /** Back to the empty upload form, e.g. after a failed job. */
  protected reset(): void {
    this.job.set(null);
    this.file.set(null);
    this.cached.set(false);
    this.error.set(null);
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
