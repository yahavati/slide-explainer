import { Routes } from '@angular/router';

import { PresentationPage } from './presentation-page/presentation-page';
import { UploadPage } from './upload-page/upload-page';

// Which URL shows which screen. :id and :n are placeholders (like {job_id} in FastAPI);
// withComponentInputBinding (app.config.ts) hands them to the component's inputs.
export const routes: Routes = [
  { path: '', component: UploadPage, title: 'Slide Explainer' },
  { path: 'deck/:id', redirectTo: 'deck/:id/slide/1' },
  { path: 'deck/:id/slide/:n', component: PresentationPage, title: 'Presentation' },
  { path: '**', redirectTo: '' }, // any unknown URL -> the upload screen
];
