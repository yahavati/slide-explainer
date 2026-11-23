import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { API_BASE } from '../api.service';
import { UploadPage } from './upload-page';

// The test browser (jsdom) has no DataTransfer, so build a one-file FileList by hand.
function fileList(file: File): FileList {
  return { 0: file, length: 1, item: () => file } as unknown as FileList;
}

describe('UploadPage', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [UploadPage],
      providers: [provideHttpClient(), provideHttpClientTesting()],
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

  it('uploads the PDF and shows the job stage', async () => {
    const fixture = TestBed.createComponent(UploadPage);
    const page = fixture.componentInstance as any;
    const server = TestBed.inject(HttpTestingController);

    page.pick(fileList(new File(['%PDF'], 'deck.pdf')));
    page.start();
    server.expectOne(`${API_BASE}/upload`).flush({
      job_id: 'abc',
      status: 'processing',
      stage: 'explain',
      done: 3,
      total: 10,
      cost_usd: 0.25,
      error: null,
    });
    await fixture.whenStable();

    const text = fixture.nativeElement.textContent;
    expect(text).toContain('Explaining slides');
    expect(text).toContain('3 / 10 slides explained');
    expect(text).toContain('$0.25');
  });
});
