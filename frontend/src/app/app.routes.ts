import { Routes } from '@angular/router';

import { ChatPage } from './chat-page/chat-page';
import { PresentationPage } from './presentation-page/presentation-page';
import { QuizPage } from './quiz-page/quiz-page';
import { SummaryPage } from './summary-page/summary-page';
import { UploadPage } from './upload-page/upload-page';

// Which URL shows which screen. :id and :at are placeholders (like {job_id} in FastAPI);
// withComponentInputBinding (app.config.ts) hands them to the component's inputs.
// :at names one screen of the presentation: start, slide-12, section-6 or end.
// One route for all of them, so Angular keeps the same page (and the loaded deck) while moving.
export const routes: Routes = [
  { path: '', component: UploadPage, title: 'Slide Explainer' },
  { path: 'deck/:id', redirectTo: 'deck/:id/start' },
  // listed before :at, which would otherwise catch "summary", "quiz" or "chat" as a screen name
  { path: 'deck/:id/summary', component: SummaryPage, title: 'Summary' },
  { path: 'deck/:id/quiz', component: QuizPage, title: 'Quiz' },
  { path: 'deck/:id/chat', component: ChatPage, title: 'Chat' },
  { path: 'deck/:id/:at', component: PresentationPage, title: 'Presentation' },
  { path: '**', redirectTo: '' }, // any unknown URL -> the upload screen
];
