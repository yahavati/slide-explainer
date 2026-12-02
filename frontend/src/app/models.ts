// TypeScript types that mirror the Pydantic models in src/slide_explainer/schemas.py
// and jobs.py. They exist only while coding (the build removes them): they catch typos
// like `slide.indx` before the app runs. The server already validated the data.

export type SlideType = 'text' | 'diagram' | 'formula' | 'code' | 'table' | 'title';
export type SlideRole = 'intro' | 'definition' | 'example' | 'deep_dive' | 'recap' | 'other';
export type TransitionKind = 'deck_intro' | 'continue' | 'new_section' | 'return' | 'deck_outro';

/** The explanations' language (language.py): the deck's own, Hebrew or English. */
export type Language = 'auto' | 'he' | 'en';

export interface JobStatus {
  job_id: string;
  status: 'processing' | 'done' | 'failed';
  stage: string; // the stage running now: extract, map, explain, ... done
  done: number; // slides explained so far
  total: number; // number of slides (0 until extraction finishes)
  cost_usd: number;
  error: string | null;
  warnings?: string[]; // a done job with parts missing, e.g. a failed summary
  language?: Language; // chosen at upload
}

/**
 * Where and how to send the file. In AWS: a presigned POST, a short-lived permit to upload
 * exactly this file to S3. Locally: the server's /upload-file, standing in for S3.
 */
export interface UploadPermit {
  url: string;
  fields: Record<string, string>; // form fields sent before the file (path, signed rules...)
}

/** POST /upload-url's answer: a job, plus whether it is an earlier job for the same PDF. */
export interface UploadResult extends JobStatus {
  cached: boolean; // true: already explained, nothing new runs (no new cost)
  upload?: UploadPermit | null; // a new PDF: where to send the file; null when cached
}

export interface Slide {
  index: number;
  image_path: string; // e.g. "pages/page_001.png" (rewritten by the API)
  raw_text: string;
  source_pages: number[];
  step_image_paths: string[];
  is_walkthrough: boolean;
  last_page_missing_text: boolean;
}

export interface Section {
  title: string;
  first_slide: number;
  last_slide: number;
  summary: string;
}

export interface Concept {
  name: string;
  defined_on_slide: number;
}

export interface DeckMap {
  deck_title: string;
  main_topic: string;
  audience_level: 'intro' | 'intermediate' | 'advanced';
  sections: Section[];
  key_concepts: Concept[];
  slide_roles: Record<string, SlideRole>; // JSON keys are always strings: "12"
  depends_on: Record<string, number[]>;
}

export interface SlideExplanation {
  slide_index: number;
  title: string;
  explanation: string;
  key_points: string[];
  terms: Record<string, string>; // term -> short definition
  step_notes?: string[]; // one per step image; missing in outputs made before step notes
}

export interface Transition {
  before_slide: number; // the slide it leads into; deck_outro uses last slide + 1
  kind: TransitionKind;
  text: string;
  closes_section: string | null;
  opens_section: string | null;
  return_to_slide: number | null;
}

export interface QuizQuestion {
  question: string;
  options: string[];
  answer_index: number; // 0-based index into options
  source_slides: number[];
  explanation: string;
}

/** What deck.json holds (RESULTS_BASE/<id>/deck.json): everything the presentation needs. */
export interface Deck {
  deck_map: DeckMap;
  slides: Slide[];
  explanations: SlideExplanation[];
  transitions: Transition[];
  summary: string;
  quiz: QuizQuestion[];
}
