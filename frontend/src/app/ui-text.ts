import { Injectable, computed, signal } from '@angular/core';

import { Direction } from './direction';

/** Every label the app shows around the deck's own text, in each language. */
export interface UiText {
  // top bar and tabs
  contents: string;
  closeContents: string;
  presentation: string;
  summary: string;
  quiz: string;
  chat: string;
  download: string;
  // loading and errors
  loading: string;
  loadError: string;
  backToUpload: string;
  noSuchPage: string;
  goToStart: string;
  // presentation
  previous: string;
  next: string;
  slide: (n: number) => string;
  slides: (first: number, last: number) => string;
  stepOf: (step: number, total: number) => string;
  slideImage: (n: number, step: number) => string;
  start: string;
  weFinished: (section: string) => string;
  continue: string;
  theEnd: string;
  startAgain: string;
  // explanation panel
  goToSlide: (n: number) => string;
  keyPoints: string;
  terms: (count: number) => string;
  noExplanation: string;
  // quiz
  questionOf: (n: number, total: number) => string;
  correct: string;
  notQuite: string;
  source: string;
  nextQuestion: string;
  seeScore: string;
  answeredRight: string;
  allCorrect: string;
  retryWrong: (count: number) => string;
  startOver: string;
  noQuiz: string;
}

const EN: UiText = {
  contents: 'Contents',
  closeContents: 'Close contents',
  presentation: 'Presentation',
  summary: 'Summary',
  quiz: 'Quiz',
  chat: 'Chat',
  download: 'Download .md',
  loading: 'Loading…',
  loadError: 'Could not load this deck. Is the server running (uv run slide-api)?',
  backToUpload: 'Back to upload',
  noSuchPage: 'No such page in this deck.',
  goToStart: 'Go to the start',
  previous: 'Previous',
  next: 'Next',
  slide: (n) => `Slide ${n}`,
  slides: (a, b) => `Slides ${a}–${b}`,
  stepOf: (a, b) => `Step ${a} of ${b}`,
  slideImage: (n, step) => `Slide ${n}, step ${step}`,
  start: 'Start',
  weFinished: (s) => `We finished: ${s}`,
  continue: 'Continue',
  theEnd: 'The end',
  startAgain: 'Start again',
  goToSlide: (n) => `Go to slide ${n}`,
  keyPoints: 'Key points',
  terms: (c) => `Terms (${c})`,
  noExplanation: 'This slide has no explanation (it failed in the pipeline).',
  questionOf: (a, b) => `Question ${a} of ${b}`,
  correct: 'Correct!',
  notQuite: 'Not quite.',
  source: 'Source:',
  nextQuestion: 'Next question',
  seeScore: 'See my score',
  answeredRight: 'Questions answered right.',
  allCorrect: 'All correct. Well done!',
  retryWrong: (c) => `Try the wrong ones again (${c})`,
  startOver: 'Start over',
  noQuiz: 'This deck has no quiz.',
};

const HE: UiText = {
  contents: 'תוכן עניינים',
  closeContents: 'סגירת תוכן העניינים',
  presentation: 'מצגת',
  summary: 'סיכום',
  quiz: 'בוחן',
  chat: 'צ׳אט',
  download: 'הורדה (Markdown)',
  loading: 'טוען…',
  loadError: 'לא ניתן לטעון את המצגת. האם השרת פועל (uv run slide-api)?',
  backToUpload: 'חזרה להעלאה',
  noSuchPage: 'אין עמוד כזה במצגת.',
  goToStart: 'לתחילת המצגת',
  previous: 'הקודם',
  next: 'הבא',
  slide: (n) => `שקופית ${n}`,
  slides: (a, b) => `שקופיות ${a}–${b}`,
  stepOf: (a, b) => `שלב ${a} מתוך ${b}`,
  slideImage: (n, step) => `שקופית ${n}, שלב ${step}`,
  start: 'התחלה',
  weFinished: (s) => `סיימנו: ${s}`,
  continue: 'המשך',
  theEnd: 'סוף',
  startAgain: 'מההתחלה',
  goToSlide: (n) => `לשקופית ${n}`,
  keyPoints: 'נקודות מפתח',
  terms: (c) => `מונחים (${c})`,
  noExplanation: 'לשקופית הזו אין הסבר (הייתה שגיאה בעיבוד).',
  questionOf: (a, b) => `שאלה ${a} מתוך ${b}`,
  correct: 'נכון!',
  notQuite: 'לא בדיוק.',
  source: 'מקור:',
  nextQuestion: 'לשאלה הבאה',
  seeScore: 'לציון שלי',
  answeredRight: 'תשובות נכונות.',
  allCorrect: 'הכול נכון. כל הכבוד!',
  retryWrong: (c) => `לנסות שוב את השגויות (${c})`,
  startOver: 'להתחיל מחדש',
  noQuiz: 'למצגת הזו אין בוחן.',
};

/** Both sets, for the test that checks they have the same labels. */
export const UI_TEXT = { ltr: EN, rtl: HE } as const;

/**
 * The labels for the deck on screen. Each deck page creates its own (providers: [Labels])
 * and sets dir; the components inside that page get the same one with inject(Labels).
 * Outside a page (e.g. a component alone in a test) the app-wide one gives English.
 */
@Injectable({ providedIn: 'root' })
export class Labels {
  readonly dir = signal<Direction>('ltr');
  readonly t = computed(() => UI_TEXT[this.dir()]);
}
