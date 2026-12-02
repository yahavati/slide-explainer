import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, from, map, of, switchMap } from 'rxjs';

import { environment } from '../environments/environment';
import { sha256 } from './fingerprint';
import { Deck, JobStatus, Language, UploadPermit, UploadResult } from './models';

/** The backend: the FastAPI server locally, API Gateway in AWS (src/environments/). */
export const API_BASE = environment.apiBase;

/**
 * Where a finished job's files are read from: <RESULTS_BASE>/<job id>/deck.json, export.md,
 * pages/*.png. Locally the FastAPI server; in AWS CloudFront, in front of S3 results/.
 */
export const RESULTS_BASE = environment.resultsBase;

/** The one place that talks to the backend. Components ask Angular for it with inject(). */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  /**
   * Upload a PDF in two requests, the same locally and in AWS:
   * 1. its fingerprint to /upload-url: a known PDF gets its earlier job back (no upload, no cost)
   * 2. a new PDF: the file itself to the permit's address (S3 in AWS), which starts the pipeline
   */
  upload(file: File, language: Language = 'auto'): Observable<UploadResult> {
    return from(sha256(file)).pipe(
      // from(): the Promise from sha256 as an Observable, so it can start the chain
      switchMap((hash) =>
        this.http.post<UploadResult>(`${API_BASE}/upload-url`, { sha256: hash, language }),
      ),
      // switchMap: when a step gives a value, start the next request with it
      switchMap(
        (job) =>
          job.cached || !job.upload
            ? of(job) // known PDF: no second request; of() passes the job straight on
            : this.send(job.upload, file).pipe(map(() => job)), // S3 answers empty: keep the job
      ),
    );
  }

  /** Request 2: the permit's fields, then the file (S3 wants the file last), as a form. */
  private send(permit: UploadPermit, file: File): Observable<string> {
    const form = new FormData();
    for (const [name, value] of Object.entries(permit.fields)) form.append(name, value);
    form.append('file', file);
    return this.http.post(permit.url, form, { responseType: 'text' }); // no JSON in the answer
  }

  job(jobId: string): Observable<JobStatus> {
    return this.http.get<JobStatus>(`${API_BASE}/jobs/${jobId}`);
  }

  deck(jobId: string): Observable<Deck> {
    return this.http.get<Deck>(this.deckUrl(jobId));
  }

  /** The deck's address, for httpResource (which loads a URL straight into a signal). */
  deckUrl(jobId: string): string {
    return `${RESULTS_BASE}/${jobId}/deck.json`;
  }

  /** The whole explained deck as one Markdown file; the server makes the browser save it. */
  exportUrl(jobId: string): string {
    return `${RESULTS_BASE}/${jobId}/export.md`;
  }

  /** Full URL of an output file, e.g. a slide image for <img [src]="...">. */
  fileUrl(jobId: string, path: string): string {
    return `${RESULTS_BASE}/${jobId}/${path}`;
  }
}
