import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { Deck, JobStatus, UploadResult } from './models';

/** The FastAPI server (api.py). In production (week 7) this becomes the API Gateway address. */
export const API_BASE = 'http://localhost:8000';

/** The one place that talks to the backend. Components ask Angular for it with inject(). */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  /** Upload a PDF; the server starts the pipeline and returns the new job. */
  upload(file: File): Observable<UploadResult> {
    const form = new FormData();
    form.append('file', file); // the parameter name FastAPI expects (file: UploadFile)
    return this.http.post<UploadResult>(`${API_BASE}/upload`, form);
  }

  job(jobId: string): Observable<JobStatus> {
    return this.http.get<JobStatus>(`${API_BASE}/jobs/${jobId}`);
  }

  deck(jobId: string): Observable<Deck> {
    return this.http.get<Deck>(this.deckUrl(jobId));
  }

  /** The deck's address, for httpResource (which loads a URL straight into a signal). */
  deckUrl(jobId: string): string {
    return `${API_BASE}/jobs/${jobId}/deck`;
  }

  /** The whole explained deck as one Markdown file; the server makes the browser save it. */
  exportUrl(jobId: string): string {
    return `${API_BASE}/jobs/${jobId}/export.md`;
  }

  /** Full URL of an output file, e.g. a slide image for <img [src]="...">. */
  fileUrl(jobId: string, path: string): string {
    return `${API_BASE}/jobs/${jobId}/files/${path}`;
  }
}
