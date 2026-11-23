import { Routes } from '@angular/router';

import { PresentationPage } from './presentation-page/presentation-page';
import { UploadPage } from './upload-page/upload-page';

// Which URL shows which screen. :id and :at are placeholders (like {job_id} in FastAPI);
// withComponentInputBinding (app.config.ts) hands them to the component's inputs.
// :at names one screen of the presentation: start, slide-12, section-6 or end.
// One route for all of them, so Angular keeps the same page (and the loaded deck) while moving.
export const routes: Routes = [
  { path: '', component: UploadPage, title: 'Slide Explainer' },
  { path: 'deck/:id', redirectTo: 'deck/:id/start' },
  { path: 'deck/:id/:at', component: PresentationPage, title: 'Presentation' },
  { path: '**', redirectTo: '' }, // any unknown URL -> the upload screen
];
