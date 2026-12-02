import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { API_BASE, ApiService, RESULTS_BASE } from './api.service';
import { JobStatus, UploadResult } from './models';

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

  const JOB: JobStatus = {
    job_id: 'abc',
    status: 'processing',
    stage: 'uploaded',
    done: 0,
    total: 0,
    cost_usd: 0,
    error: null,
  };

  it('sends the fingerprint first, then the file to the permit address', async () => {
    const file = new File(['abc'], 'deck.pdf', { type: 'application/pdf' });
    const permit = {
      url: 'https://storage.test/',
      fields: { key: 'uploads/abc.pdf', policy: 'p' },
    };
    let received: UploadResult | undefined;

    api.upload(file).subscribe((job) => (received = job));

    // request 1: only the fingerprint (it is computed first, so wait for the request)
    const ask = await vi.waitFor(() => server.expectOne(`${API_BASE}/upload-url`));
    expect(ask.request.body).toEqual({
      sha256: 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
      language: 'auto', // the default: the deck's own language
    });
    ask.flush({ ...JOB, cached: false, upload: permit });

    // request 2: the permit's fields, then the file, to the permit's address
    const send = server.expectOne('https://storage.test/');
    const form = send.request.body as FormData;
    expect([...form.keys()]).toEqual(['key', 'policy', 'file']); // the file last
    expect(form.get('file')).toBe(file);
    send.flush(''); // S3 answers with no body
    expect(received?.job_id).toBe('abc');
  });

  it('sends the chosen language with the fingerprint', async () => {
    api.upload(new File(['abc'], 'deck.pdf'), 'he').subscribe();

    const ask = await vi.waitFor(() => server.expectOne(`${API_BASE}/upload-url`));
    expect(ask.request.body.language).toBe('he');
    ask.flush({ ...JOB, status: 'done', cached: true, upload: null });
  });

  it('sends no file when the PDF was already explained', async () => {
    let received: UploadResult | undefined;

    api.upload(new File(['abc'], 'deck.pdf')).subscribe((job) => (received = job));
    const ask = await vi.waitFor(() => server.expectOne(`${API_BASE}/upload-url`));
    ask.flush({ ...JOB, status: 'done', cached: true, upload: null });

    expect(received?.cached).toBe(true); // and verify() checks no second request was sent
  });

  it('asks for job status and deck at the right URLs', () => {
    api.job('abc').subscribe();
    api.deck('abc').subscribe();

    expect(server.expectOne(`${API_BASE}/jobs/abc`).request.method).toBe('GET');
    expect(server.expectOne(`${RESULTS_BASE}/abc/deck.json`).request.method).toBe('GET');
  });

  it('builds file URLs for images', () => {
    expect(api.fileUrl('abc', 'pages/page_001.png')).toBe(`${RESULTS_BASE}/abc/pages/page_001.png`);
  });
});
