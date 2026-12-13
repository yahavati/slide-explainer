# Slide Explainer

Upload a PDF of a slide deck (a lecture, a course, a work presentation) and get back a
**continuous, explained lecture**:

- an explanation for every slide, shown next to the slide image
- transitions between slides, so the whole deck reads like one lecture
- a connected summary of the deck, organized by sections
- practice quiz questions with answers and source slides
- a Markdown export of everything

It works with English and Hebrew decks (right-to-left layout), and the explanation language
can be chosen per upload: the same as the slides, Hebrew, or English.

Behind it is a **multi-agent LLM pipeline** (LangGraph) running as an **event-driven,
serverless system on AWS** (Lambda, S3, DynamoDB, API Gateway, CloudFront), with an Angular front end.

---

## Architecture

### The pipeline

```mermaid
flowchart LR
    PDF[PDF] --> X[Extractor<br/>no LLM]
    X --> M[Deck Mapper]
    M --> R[Router]
    R --> E1[Text / Table<br/>Explainer]
    R --> E2[Diagram<br/>Explainer]
    R --> E3[Formula / Code<br/>Explainer]
    R --> E4[Walkthrough<br/>Explainer]
    E1 & E2 & E3 & E4 --> C{Critic}
    C -- rejected, max 2 retries --> E1
    C -- approved --> T[Transitions]
    T --> S[Summarizer]
    S --> Q[Quiz]
```

| Step | Model | What it does |
|---|---|---|
| **Extractor** | none (PyMuPDF) | Every page becomes a PNG + its text. Beamer "overlay" pages (one slide saved as several PDF pages) are merged back into one slide, by the footer counter or by comparing text and figures. |
| **Deck Mapper** | strong | Reads the whole deck first and builds a `DeckMap`: title, sections, key concepts, the role of each slide, and which earlier slides each slide depends on. Every later agent gets this map as context. |
| **Router** | cheap | Labels each slide: text, diagram, formula, code, table or title. |
| **Explainers** | strong, vision | Run **in parallel**, one per slide, each specialized by slide type. A slide whose figure evolves over 3+ pages (e.g. a search tree expanding node by node) goes to the Walkthrough Explainer, which explains it step by step. |
| **Critic** | cheap | Checks every claim against the slide and rejects inventions. A rejected slide is rewritten, at most 2 times. |
| **Transitions** | cheap | The **kind** of transition (deck intro, same section, new section, back to an earlier concept, deck outro) is decided **in code** from the map; the model only writes the text. |
| **Summarizer** | strong | One connected summary, organized by the map's sections. |
| **Quiz** | strong | Questions spread over the sections. Code decides how many per section, validates every question, and spreads the correct answers evenly over A-D. |

Design choices:
- **Every agent returns a Pydantic model.** Invalid JSON is retried with the validation error.
- **One LLM client** for all agents (`llm/client.py`): retries, token and cost tracking per call,
  and the output-language rule applied in one place.
- **Code decides, the model writes.** Anything that can be computed (transition kinds, question
  counts, answer positions, which explainer to use) is decided in code, so it is testable and cheap.

### The cloud (AWS)

```mermaid
flowchart LR
    B[Browser<br/>Angular app] -- "1. POST /upload-url<br/>(SHA-256 of the PDF)" --> AG[API Gateway]
    AG --> UL[upload-url Lambda]
    UL -- "cache check +<br/>new job" --> DB[(DynamoDB<br/>jobs)]
    UL -- "2. presigned URL" --> B
    B -- "3. upload PDF directly" --> S3U[(S3<br/>uploads/)]
    S3U -- "4. S3 event" --> PL[pipeline Lambda<br/>container image]
    PL -- progress --> DB
    PL -- results --> S3R[(S3<br/>results/)]
    B -- "5. GET /jobs/{id} (poll)" --> AG
    AG --> ST[status Lambda]
    ST --> DB
    B -- "6. slides, JSON, Markdown" --> CF[CloudFront]
    CF --> S3R
```

1. The browser computes the **SHA-256** of the PDF and sends only the hash.
   The upload-url Lambda looks it up in DynamoDB: if the same PDF (with the same pipeline version
   and language) was already explained, the old job is returned at **zero cost**.
2. Otherwise it creates a job and returns a **presigned S3 URL** (5 minutes, PDF only, max 50 MB).
3. The browser uploads the PDF **straight to S3**; big files never pass through the API.
4. The upload fires an **S3 event** that starts the pipeline Lambda (a Docker image in ECR,
   2 GB memory, 15-minute limit). It reads the API key from **SSM Parameter Store**, works in `/tmp`,
   and writes progress (e.g. 12/33 slides) to DynamoDB.
5. The browser polls `GET /jobs/{id}`; the status Lambda does one DynamoDB read.
6. When the job is done, the browser loads the results through **CloudFront**, which serves both the
   Angular app and the results from private S3 buckets (Origin Access Control).

Why this design:
- **Pay per use.** A demo is idle most of the time; idle, this costs almost nothing.
- **Decoupled.** The pipeline and the status endpoint never call each other; they share the job record.
- **Safe to retry.** S3 events are delivered at least once, so the pipeline checks the job state
  first and ignores an event it already handled. The cache key (file hash + pipeline version +
  language) means the same work is never paid for twice, and a code change invalidates old results.
- **Least privilege.** Each Lambda has its own IAM role (e.g. the status function can only read one table).
- **Same code locally and in the cloud.** Storage sits behind two interfaces (`JobStore`,
  `ResultStore`): files locally, DynamoDB and S3 in AWS. A small FastAPI server (`api.py`) offers
  the same endpoints as API Gateway.

AWS configuration (IAM policies, CORS, lifecycle rules, the DynamoDB table, the CloudFront function)
is in [`infra/`](infra/). Every service and setup step is explained in [`docs/SERVERLESS.md`](docs/SERVERLESS.md).

---

## Evaluation

Three systems compared on two decks (Introduction to ML, 11 slides; Planning, 36 slides with
4 walkthroughs), with hand-written key points and an LLM judge whose verdicts were checked by hand:

| Metric (ML / Planning) | Single-call baseline | Multi-agent, no Critic | Multi-agent + Critic |
|---|---|---|---|
| Coverage of key points | 94% / 100% | 100% / 100% | 100% / 100% |
| Real errors | 1 / 1-2 | 1 / 0 | 1 / 1 |
| Correct background added | 14 / 35 | 28 / 86 | 28 / 87 |
| Words per slide | 148 / 144 | 418 / 407 | 418 / 407 |
| Cost per deck | $0.29 / $0.68 | — | $0.69 / $1.97 |

What I learned:
1. **Accuracy is the same.** A strong model covers the main ideas even in a single call.
2. **The multi-agent system buys depth:** ~2.8x more text, mostly correct background, for ~2.4-2.9x the cost.
3. **Negative result: the Critic showed no measured benefit** on these decks (10-13% of the cost,
   no coverage gain, no real error caught).
4. **An LLM judge must be checked by hand.** The faithfulness judge started at 15% precision and
   reached 80% after three prompt and schema fixes.

Limits: only 2 decks, both in English, and one person wrote the key points.
Full results: [`eval/results.md`](eval/results.md).

---

## Tech stack

| Area | Tools |
|---|---|
| LLM | Anthropic API (Opus for vision and reasoning, Haiku for cheap high-volume steps) |
| Orchestration | LangGraph (state graph, parallel fan-out, retry loop) |
| Data | PyMuPDF, Pydantic |
| Backend | Python 3.11, FastAPI (local), AWS Lambda handlers |
| Cloud | Lambda (container image), ECR, S3, DynamoDB, API Gateway (HTTP API), CloudFront, SSM, CloudWatch |
| Front end | Angular + TypeScript |
| Tests | pytest with a fake LLM, moto (fake AWS), Angular unit tests |

---

## Run it locally

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), Node.js, and an Anthropic API key.

```bash
uv sync                  # create .venv and install dependencies
cp .env.example .env     # then set ANTHROPIC_API_KEY
```

**Command line:**

```bash
uv run slide-run path/to/deck.pdf                  # the full pipeline
uv run slide-run path/to/deck.pdf --language he    # explanations in Hebrew
uv run slide-baseline path/to/deck.pdf             # the single-call baseline, for comparison
```

Outputs go to `outputs/<deck-name>/`: slide images, explanations, transitions, summary, quiz,
a Markdown export, and a cost report (tokens, $ and latency per call).
Each agent can also run on its own (`slide-extract`, `slide-map`, `slide-route`, `slide-explain`,
`slide-critic`, `slide-transitions`, `slide-summarize`, `slide-quiz`).

**The web app:**

```bash
uv run slide-api                    # local API on http://localhost:8000
cd frontend && npm install && npm start    # app on http://localhost:4200
```

A full run costs roughly $0.05-0.06 per slide. Set a monthly spending limit in the Anthropic console.

---

## Tests

```bash
uv run pytest                 # backend: fake LLM, fake AWS (moto), no API cost
cd frontend && npm test       # front end
```

---

## Project structure

```
src/slide_explainer/
├── ingest/        # PDF -> images + text, overlay merging
├── agents/        # mapper, router, explainers, critic, transitions, summarizer, quiz
├── prompts/       # one prompt file per agent
├── llm/           # unified client, retries, cost tracking
├── handlers/      # AWS Lambda entry points: upload_url, pipeline, status
├── graph.py       # the LangGraph pipeline
├── api.py         # local FastAPI server (same endpoints as AWS)
├── cache.py       # cache key: file hash + pipeline version + language
├── jobs.py, results.py, aws_stores.py   # storage interfaces, local and AWS
└── baseline.py    # single-call baseline
frontend/          # Angular app
infra/             # AWS configuration
eval/              # key points, metrics, results
tests/             # pytest
docs/              # cloud and front-end design notes
```
