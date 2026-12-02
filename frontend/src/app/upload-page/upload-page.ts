import { CurrencyPipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { switchMap, takeWhile, timer } from 'rxjs';

import { ApiService } from '../api.service';
import { JobStatus, Language } from '../models';

/** Friendly names for the pipeline stages (JobStatus.stage). */
const STAGES: Record<string, string> = {
  uploaded: 'Starting',
  queued: 'Starting',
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

/** Bigger files are refused here, before anything is sent (S3 would refuse them too). */
const MAX_UPLOAD_MB = 50; // = MAX_UPLOAD_MB in config.py

/** What to tell the user when /upload-url or the upload itself fails. */
function uploadError(err: HttpErrorResponse): string {
  if (err.status === 400 && typeof err.error?.detail === 'string') {
    return err.error.detail; // the server's reason
  }
  if (err.status === 403) return 'The upload was refused. Please try again.'; // e.g. an expired permit
  if (err.status === 0) return 'Could not reach the server. Is it running (uv run slide-api)?';
  return 'Upload failed. Please try again.';
}

const POLL_MS = 2000; // how often to ask the server for the job status

/** The choices in the dropdown; the value is what the server gets. */
const LANGUAGE_CHOICES: { value: Language; label: string }[] = [
  { value: 'auto', label: 'Same as the slides' },
  { value: 'he', label: 'עברית (Hebrew)' },
  { value: 'en', label: 'English' },
];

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
  protected readonly languageChoices = LANGUAGE_CHOICES;
  protected readonly language = signal<Language>('auto'); // the explanations' language
  // kept apart from job: polling replaces job, and GET /jobs/{id} has no "cached" field
  protected readonly cached = signal(false);
  protected readonly stageLabel = computed(() => {
    const stage = this.job()?.stage ?? '';
    return STAGES[stage] ?? stage;
  });

  /** Keep the chosen file if it is a PDF and not too big. */
  protected pick(files: FileList | null): void {
    const chosen = files?.[0] ?? null;
    const problem = !chosen
      ? null
      : !chosen.name.toLowerCase().endsWith('.pdf')
        ? 'Please choose a PDF file'
        : chosen.size > MAX_UPLOAD_MB * 1024 * 1024
          ? `The file is larger than ${MAX_UPLOAD_MB} MB.`
          : null;
    this.file.set(problem ? null : chosen);
    this.error.set(problem);
  }

  protected start(): void {
    const file = this.file();
    if (!file) return;
    this.error.set(null);
    this.api.upload(file, this.language()).subscribe({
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
