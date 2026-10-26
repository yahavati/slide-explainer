# Slide Explainer

A multi-agent LLM system that takes a PDF slide deck and returns per-slide explanations,
transitions that read like one continuous lecture, a connected summary, a practice quiz,
and a RAG chat over the deck. See [CLAUDE.md](CLAUDE.md) for the full architecture and plan.

> Work in progress. Week 1: PDF extraction, unified LLM client with cost tracking, and a
> single-call baseline.

## Setup

```bash
uv sync                 # creates .venv and installs dependencies
cp .env.example .env    # then set ANTHROPIC_API_KEY
```

## Usage (week 1)

```bash
# PDF -> PNG per page (150 DPI) + extracted text
uv run slide-extract path/to/deck.pdf

# Single-call baseline: all slides in one request -> explanations, summary, quiz
uv run slide-baseline path/to/deck.pdf
```

Beamer overlay pages (one slide saved as several PDF pages) are merged into one slide;
`--no-merge` turns that off.

Outputs go to `outputs/<deck-name>/`: `pages/` (one PNG per PDF page), `slides.json`, `baseline.json`,
`baseline.md`, and `baseline_cost.json` (tokens, $ and latency per call).

## Tests

```bash
uv run pytest
```
