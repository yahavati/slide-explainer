import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { API_BASE, ApiService } from './api.service';
import { JobStatus } from './models';

// A fake server: requests are caught by HttpTestingController, nothing goes over the network.
describe('ApiService', () => {
  let api: ApiService;
  let server: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    api = TestBed.inject(ApiService);
    server = TestBed.inject(HttpTestingController);
  });

  afterEach(() => server.verify()); // fails if a request was sent that no test expected

  it('uploads the PDF as form field "file"', () => {
    const file = new File(['%PDF'], 'deck.pdf', { type: 'application/pdf' });
    let received: JobStatus | undefined;

    api.upload(file).subscribe((job) => (received = job));

    const req = server.expectOne(`${API_BASE}/upload`);
    expect(req.request.method).toBe('POST');
    expect((req.request.body as FormData).get('file')).toBe(file);
    const job: JobStatus = {
      job_id: 'abc',
      status: 'processing',
      stage: 'uploaded',
      done: 0,
      total: 0,
      cost_usd: 0,
      error: null,
    };
    req.flush(job); // the fake server answers
    expect(received).toEqual(job);
  });

  it('asks for job status and deck at the right URLs', () => {
    api.job('abc').subscribe();
    api.deck('abc').subscribe();

    expect(server.expectOne(`${API_BASE}/jobs/abc`).request.method).toBe('GET');
    expect(server.expectOne(`${API_BASE}/jobs/abc/deck`).request.method).toBe('GET');
  });

  it('builds file URLs for images', () => {
    expect(api.fileUrl('abc', 'pages/page_001.png')).toBe(
      `${API_BASE}/jobs/abc/files/pages/page_001.png`,
    );
  });
});
