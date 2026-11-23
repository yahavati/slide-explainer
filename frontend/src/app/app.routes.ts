import { Routes } from '@angular/router';

import { UploadPage } from './upload-page/upload-page';

// Which URL shows which screen. More screens (presentation, summary, quiz) come next.
export const routes: Routes = [
  { path: '', component: UploadPage, title: 'Slide Explainer' },
  { path: '**', redirectTo: '' }, // any unknown URL -> the upload screen
];
