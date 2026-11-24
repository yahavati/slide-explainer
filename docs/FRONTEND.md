# Front end design (Week 6)

The app is **Angular + TypeScript**. `ng build` turns it into static files (HTML, CSS, JS).
Locally it talks to `api.py` (FastAPI); in production the same files are served from
S3 + CloudFront and call API Gateway. Only the API address changes between the two.

**Main idea: it looks like a presentation.** The student sees one slide at a time, with the
original slide large on one side and its explanation beside it, so they can read both together.
They move forward and back like in PowerPoint.

## 1. Screens

| Screen | Purpose | Opens from |
|---|---|---|
| Upload | drop a PDF, start the pipeline, watch progress | start page |
| Presentation | slide + explanation, one at a time (the main screen) | when the job is done |
| Summary | the connected summary, by section | top bar, closing screen |
| Quiz | practice questions with answers | top bar, closing screen |
| Chat | Q&A over the deck (RAG) | top bar; a "coming soon" placeholder until RAG is finished |

## 2. Upload screen

```
┌──────────────────────────────────────────────┐
│          Drop a PDF here, or click           │
│                [ Explain ]                   │
│                                              │
│  Explaining slides ██████████░░░░  12 / 33   │
│  Cost so far: $0.84                          │
└──────────────────────────────────────────────┘
```
- Stages in the order the pipeline runs: extracting → mapping → routing → explaining (n / m) →
  checking → transitions → summary → quiz → done.
- The page polls `GET /jobs/{id}` every few seconds. If the job fails, it shows the error and a "Try again" button.

## 3. Presentation screen (main)

```
┌────────────────────────────────────────────────────────────────────┐
│ ☰ Contents   Planning: Delete Relaxation   Section 2: Heuristics  │
│                                      Summary · Quiz · Chat         │
├──────────────────────────────────────┬─────────────────────────────┤
│                                      │ ┄ continuing from the last  │
│                                      │   slide, one quiet line ┄   │
│        ORIGINAL SLIDE                │ Slide 12: hmax              │
│        (large, as in the PDF)        │ explanation…                │
│                                      │ • key points                │
│                                      │ ▸ terms (expandable)        │
├──────────────────────────────────────┴─────────────────────────────┤
│   ◀ Previous        ━━━━━━━━━━━░░░░░░   12 / 36        Next ▶       │
└────────────────────────────────────────────────────────────────────┘
```
- **The slide** takes about 60% of the width; the explanation panel takes the rest and scrolls on its own.
  Clicking the slide opens it full screen.
- **Explanation panel**, from top to bottom:
  - the transition line (`continue` or `return`)
  - the title
  - the explanation
  - the key points
  - the terms, collapsed by default
- **Navigation:**
  - the ◀ / ▶ buttons, or the ← / → keys
  - a progress bar and a "12 / 36" counter
  - the current screen is kept in the URL (`/deck/<id>/start`, `/deck/<id>/slide-12`,
    `/deck/<id>/section-6`, `/deck/<id>/end`), so a refresh or a shared link opens the same screen
- **Contents (☰):** a side drawer built from the deck map. It lists each section with its slides
  (number and title), highlights the current slide, and jumps to a slide when you click it.
- **Phone (narrow screen):** the slide on top, the explanation below, and swipe left or right to move.

### Walkthrough slides
A slide with `is_walkthrough=True` (for example, a search tree that grows node by node) plays like an animation:
- → first steps through `step_image_paths`, then moves to the next slide.
- ← steps back through the images.
- Under the image: "Step 5 of 14" with small step dots (blue once seen). The explanation panel
  stays the same while the steps change.
- URL: step 1 is `slide-27`, later steps are `slide-27-2` … `slide-27-14`.

Slides with several key-step images (`last_page_missing_text`) work the same way, with fewer steps.

## 4. Transitions: presentation style

The kind comes from `transitions.json` (decided in code); the UI only chooses how each kind looks.
`new_section` must look clearly different from `continue`.

| Kind | Shown as |
|---|---|
| `deck_intro` | **Opening screen** before slide 1: the deck title, the intro text, the list of sections, and a "Start ▶" button |
| `new_section` | **Section screen**, a full step of its own between two slides: a big section name, "We finished: …" (closes_section), what comes next and why. Counts as one → press. |
| `continue` | One quiet line in muted gray at the top of the explanation panel |
| `return` | A line at the top of the panel, "↩ Back to X from slide 4", where "slide 4" is a link. Back returns to where you were. |
| `deck_outro` | **Closing screen** after the last slide: the wrap-up text and two buttons, "Summary" and "Quiz" |

So the order of steps is: opening → slide 1 → … → section screen → slide k → … → closing.

## 5. Summary screen
- `summary.md` rendered as formatted text, with section headings.
- "Slide N" mentions become links back into the presentation.

## 6. Quiz screen
- One card per question: the question and four options (A–D).
- When the student picks an option:
  - it turns green if right, red if wrong, and the correct option is marked
  - the explanation appears, with links to the source slides
- A "Next question" button; at the end, the score ("7 / 10") and a "Review wrong answers" option.

## 7. Hebrew (right-to-left)
- **Detecting the language:** if most of the letters in the slide text are Hebrew, the whole app
  switches to RTL (`dir="rtl"`).
- **What flips in RTL:**
  - the explanation panel moves to the LEFT of the slide
  - "Next" points left (◀), and the ← key means next
  - lists and text align to the right
- **What doesn't flip:** the slide image itself, and formulas or code inside the text.
- **Font:** Rubik (supports Hebrew and Latin), from Google Fonts.

## 8. Look
- Clean and quiet, so the slide is the focus: white (or dark) background, one accent color (blue)
  for links, progress and section screens.
- Light and dark mode follow the system setting.
- Section screens use the accent color as background, so they stand out from slides.
- Keyboard-friendly: every action works without a mouse; focus is visible.

## 9. Data the UI reads

Everything comes from the files the pipeline already writes (in production, from S3 `results/<job>/`):

| File | Used for |
|---|---|
| `deck_map.json` | title, sections (contents drawer, section names) |
| `slides.json` + `pages/*.png` | slide images, step images, walkthrough flag |
| `explanations.json` | the explanation panel |
| `transitions.json` | opening, section and closing screens, the quiet lines |
| `summary.md` | Summary screen |
| `quiz.json` | Quiz screen |

API (same endpoints locally and in production):
- `POST /upload-url`: returns where to upload the PDF; locally, an upload endpoint on FastAPI
- `GET /jobs/{id}`: status, stage, progress (n / m) and cost so far
- `GET /jobs/{id}/results/...`: the files above
- `POST /ask`: the Q&A chat (after RAG)

## 10. How it maps to Angular (explained in detail when we build it)
- **Components** (one piece of screen each): `UploadPage`, `PresentationPage`, `SlideView`,
  `ExplanationPanel`, `TransitionScreen`, `ContentsDrawer`, `SummaryPage`, `QuizPage`, `ChatPage`.
- **Services** (shared logic, no screen): `ApiService` (talks to the backend).
- **`steps.ts`**: a plain function that builds the list of steps (opening, slides, walkthrough
  steps, section screens, closing) from the loaded deck. It keeps no state, so it needs no service.
- **Types:** TypeScript interfaces that mirror the Pydantic models in `schemas.py`.
- **Routing:** URLs for each screen (`/`, `/deck/:id/:at` with `:at` = start, slide-N, section-N or end, `/deck/:id/summary`, `/deck/:id/quiz`).
