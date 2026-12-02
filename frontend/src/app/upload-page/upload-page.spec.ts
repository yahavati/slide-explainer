import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { API_BASE } from '../api.service';
import { UploadPage } from './upload-page';

const NEW_JOB = {
  job_id: 'abc',
  status: 'processing',
  stage: 'uploaded',
  done: 0,
  total: 0,
  cost_usd: 0,
  error: null,
  cached: false,
  upload: { url: 'https://storage.test/', fields: { key: 'uploads/abc.pdf' } },
};

/** The first request (/upload-url) waits for the fingerprint, which takes a moment. */
function nextRequest(server: HttpTestingController, url: string) {
  return vi.waitFor(() => server.expectOne(url));
}

// The test browser (jsdom) has no DataTransfer, so build a one-file FileList by hand.
function fileList(file: File): FileList {
  return { 0: file, length: 1, item: () => file } as unknown as FileList;
}

describe('UploadPage', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [UploadPage],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
  });

  it('refuses a file that is not a PDF', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any; // protected members, read in the test

    page.pick(fileList(new File(['x'], 'notes.txt')));
    await fixture.whenStable();

    expect(page.file()).toBeNull();
    expect(fixture.nativeElement.textContent).toContain('Please choose a PDF file');
    expect(fixture.nativeElement.querySelector('button.primary').disabled).toBe(true);
  });

  it('refuses a PDF over 50 MB before sending anything', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;
    const big = new File(['%PDF'], 'big.pdf');
    Object.defineProperty(big, 'size', { value: 51 * 1024 * 1024 }); // no real 51 MB needed

    page.pick(fileList(big));
    await fixture.whenStable();

    expect(page.file()).toBeNull();
    expect(fixture.nativeElement.textContent).toContain('larger than 50 MB');
    TestBed.inject(HttpTestingController).verify(); // nothing was sent
  });

  it('uploads the PDF and shows the job stage', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;
    const server = TestBed.inject(HttpTestingController);

    page.pick(fileList(new File(['%PDF'], 'deck.pdf')));
    page.start();
    (await nextRequest(server, `${API_BASE}/upload-url`)).flush(NEW_JOB);
    server.expectOne('https://storage.test/').flush(''); // the file, sent to the permit's address
    await new Promise((r) => setTimeout(r)); // let the poll timer fire once
    server.expectOne(`${API_BASE}/jobs/abc`).flush({
      ...NEW_JOB,
      stage: 'explain',
      done: 3,
      total: 10,
      cost_usd: 0.25,
    });
    await fixture.whenStable();

    const text = fixture.nativeElement.textContent;
    expect(text).toContain('Explaining slides');
    expect(text).toContain('3 / 10 slides explained');
    expect(text).toContain('$0.25');
  });

  it('sends the language chosen in the dropdown', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;
    const server = TestBed.inject(HttpTestingController);
    await fixture.whenStable();

    const select: HTMLSelectElement = fixture.nativeElement.querySelector('.language select');
    expect(select.value).toBe('auto'); // the default
    select.value = 'he';
    select.dispatchEvent(new Event('change')); // what the browser does when the user picks
    page.pick(fileList(new File(['%PDF'], 'deck.pdf')));
    page.start();

    const ask = await nextRequest(server, `${API_BASE}/upload-url`);
    expect(ask.request.body.language).toBe('he');
  });

  it("shows the server's reason when it refuses the file", async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;
    const server = TestBed.inject(HttpTestingController);

    page.pick(fileList(new File(['%PDF'], 'deck.pdf')));
    page.start();
    (await nextRequest(server, `${API_BASE}/upload-url`)).flush(
      { detail: 'Missing or invalid sha256' },
      { status: 400, statusText: 'Bad' },
    );
    await fixture.whenStable();

    expect(fixture.nativeElement.textContent).toContain('Missing or invalid sha256');
  });

  it('lists the warnings of a finished deck', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;

    page.job.set({
      job_id: 'abc',
      status: 'done',
      stage: 'done',
      done: 3,
      total: 3,
      cost_usd: 1,
      error: null,
      warnings: ['The quiz could not be written.'],
    });
    await fixture.whenStable();

    const items = fixture.nativeElement.querySelectorAll('.warnings li');
    expect([...items].map((li: any) => li.textContent)).toEqual(['The quiz could not be written.']);
  });

  it('says when the PDF was already explained', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;
    const server = TestBed.inject(HttpTestingController);

    page.pick(fileList(new File(['%PDF'], 'deck.pdf')));
    page.start();
    const done = {
      job_id: 'abc',
      status: 'done',
      stage: 'done',
      done: 10,
      total: 10,
      cost_usd: 1.4,
      error: null,
    };
    (await nextRequest(server, `${API_BASE}/upload-url`)).flush({ ...done, cached: true });
    await new Promise((r) => setTimeout(r)); // let the poll timer fire once
    server.expectOne(`${API_BASE}/jobs/abc`).flush(done); // the poll's answer has no "cached"
    await fixture.whenStable();

    const text = fixture.nativeElement.textContent;
    expect(text).toContain('no new cost');
    expect(text).not.toContain('Cost so far');
    expect(text).toContain('Open presentation');
    expect(text).not.toContain('already being explained');
  });

  it('says when the same PDF is still being explained, and follows that run', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;
    const server = TestBed.inject(HttpTestingController);

    page.pick(fileList(new File(['%PDF'], 'deck.pdf')));
    page.start();
    const running = {
      job_id: 'abc',
      status: 'processing',
      stage: 'explain',
      done: 10,
      total: 24,
      cost_usd: 0.4,
      error: null,
    };
    (await nextRequest(server, `${API_BASE}/upload-url`)).flush({ ...running, cached: true });
    await new Promise((r) => setTimeout(r)); // let the poll timer fire once
    server.expectOne(`${API_BASE}/jobs/abc`).flush(running);
    await fixture.whenStable();

    const text = fixture.nativeElement.textContent;
    expect(text).toContain('already being explained');
    expect(text).not.toContain('Already explained');
    expect(text).toContain('10 / 24 slides explained'); // the earlier run's progress
  });
});
