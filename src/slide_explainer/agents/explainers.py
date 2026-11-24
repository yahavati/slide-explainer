"""Explainers: explain each slide using the deck map; all slides run in parallel.

With router labels, each slide gets a specialized explainer (base prompt + a focus section for
its type); without them, every slide gets the general explainer."""

import argparse
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from slide_explainer.agents.mapper import load_or_map
from slide_explainer.agents.router import uses_walkthrough
from slide_explainer.config import MAX_CONCURRENCY, OUTPUT_DIR
from slide_explainer.export import explanation_lines, explanations_markdown
from slide_explainer.ingest.pdf_extractor import extract_pdf
from slide_explainer.llm.client import Content, LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import (
    DeckMap,
    Review,
    RouteDecision,
    Slide,
    SlideExplanation,
    SlideType,
)

log = logging.getLogger(__name__)
PROMPTS_DIR = Path(__file__).parent.parent / "prompts"
PROMPT = (PROMPTS_DIR / "explainer.md").read_text(encoding="utf-8")
KINDS = ("title", "text", "diagram", "formula_code", "walkthrough")
FOCUS = {k: (PROMPTS_DIR / f"explainer_{k}.md").read_text(encoding="utf-8") for k in KINDS}
KIND_BY_TYPE: dict[SlideType, str] = {
    "title": "title",
    "text": "text",
    "table": "text",
    "diagram": "diagram",
    "formula": "formula_code",
    "code": "formula_code",
}


def deck_context(slide: Slide, deck_map: DeckMap, n_slides: int) -> str:
    """Where the slide sits in the deck, as compact text (cheaper than sending the map JSON)."""
    section = next(s for s in deck_map.sections if s.first_slide <= slide.index <= s.last_slide)
    outline = "\n".join(
        f"{'>' if s is section else ' '} {s.first_slide}-{s.last_slide} {s.title}"
        for s in deck_map.sections
    )
    role = deck_map.slide_roles.get(slide.index, "other")
    return (
        f"Deck: {deck_map.deck_title} ({deck_map.audience_level} level)\n"
        f"Topic: {deck_map.main_topic}\n"
        f"Sections (> = current):\n{outline}\n"
        f"This is slide {slide.index} of {n_slides}, role: {role}.\n"
        f"Current section: {section.title}: {section.summary}"
    )


def build_content(slide: Slide, deck_map: DeckMap, slides_by_index: dict[int, Slide]) -> Content:
    content: Content = [deck_context(slide, deck_map, len(slides_by_index))]
    for dep in deck_map.depends_on.get(slide.index, []):
        dep_text = slides_by_index[dep].raw_text
        content.append(f"--- Earlier slide {dep} (context only) ---\n{dep_text}")
    images = slide.step_image_paths or [slide.image_path]
    content.append(
        f"--- Slide {slide.index} to explain ({len(images)} image(s)) ---\n{slide.raw_text}"
    )
    content.extend(Path(p) for p in images)
    return content


def explainer_kind(slide: Slide, route: RouteDecision | None) -> str | None:
    """Which specialized explainer gets the slide; None means the general one (no route)."""
    if route is None:
        return None
    if uses_walkthrough(slide, route):
        return "walkthrough"
    return KIND_BY_TYPE[route.slide_type]


def revision_request(previous: SlideExplanation, review: Review) -> str:
    """Shown after the normal input when a fact-checker rejected the previous explanation."""
    issues = "\n".join(f"- {issue}" for issue in review.issues)
    return (
        "--- A fact-checker rejected your previous explanation ---\n"
        + "\n".join(explanation_lines(previous))
        + f"\nIssues to fix:\n{issues}\n"
        "Return a corrected explanation: fix these issues and keep everything else that was right."
    )


INTRO_MAX_CHARS = 600  # with step notes, the explanation is a short introduction


def check_step_notes(e: SlideExplanation, n_images: int) -> SlideExplanation:
    """Keep step notes only when there is exactly one per image. Otherwise fold them into the
    explanation, so nothing is lost; the UI then shows the whole text, as for a plain slide."""
    if not e.step_notes or (n_images > 1 and len(e.step_notes) == n_images):
        if e.step_notes and len(e.explanation) > INTRO_MAX_CHARS:
            # Kept as is (nothing is wrong to show), but the steps may repeat the intro.
            log.warning(
                "explainer: slide %d introduction is %d chars (> %d) despite step notes",
                e.slide_index,
                len(e.explanation),
                INTRO_MAX_CHARS,
            )
        return e
    log.warning(
        "explainer: slide %d has %d step notes for %d images; merged into the explanation",
        e.slide_index,
        len(e.step_notes),
        n_images,
    )
    text = "\n\n".join([e.explanation, *e.step_notes])
    return e.model_copy(update={"explanation": text, "step_notes": []})


def explain_slide(
    client: LLMClient,
    slide: Slide,
    deck_map: DeckMap,
    slides_by_index: dict[int, Slide],
    route: RouteDecision | None = None,
    feedback: tuple[SlideExplanation, Review] | None = None,
) -> SlideExplanation:
    kind = explainer_kind(slide, route)
    if kind is None:
        agent, system = "explainer", PROMPT
    else:
        agent, system = f"explainer_{kind}", f"{PROMPT}\n\n{FOCUS[kind]}"
    content = build_content(slide, deck_map, slides_by_index)
    if feedback is not None:
        content.append(revision_request(*feedback))
    explanation = client.structured(agent, system, content, SlideExplanation)
    # We know which slide we asked about; don't trust the model's number.
    explanation = explanation.model_copy(update={"slide_index": slide.index})
    return check_step_notes(explanation, len(slide.step_image_paths))


def explain_all(
    client: LLMClient,
    slides: list[Slide],
    deck_map: DeckMap,
    routes: dict[int, RouteDecision] | None = None,
    feedback: dict[int, tuple[SlideExplanation, Review]] | None = None,
) -> dict[int, SlideExplanation]:
    """Explain every slide in parallel. Failed slides are logged and left out of the result.
    With feedback, only those slides are rewritten."""
    slides_by_index = {s.index: s for s in slides}
    routes = routes or {}
    to_explain = [s for s in slides if s.index in feedback] if feedback else slides
    feedback = feedback or {}

    def run(slide: Slide) -> tuple[int, SlideExplanation | None]:
        try:
            route, fix = routes.get(slide.index), feedback.get(slide.index)
            return slide.index, explain_slide(client, slide, deck_map, slides_by_index, route, fix)
        except Exception as error:  # one bad slide must not lose the other paid explanations
            log.error("explainer: slide %d failed: %s", slide.index, error)
            return slide.index, None

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        results = list(pool.map(run, to_explain))
    return {index: e for index, e in results if e is not None}


def save_explanations(
    explanations: dict[int, SlideExplanation], out_dir: Path, name: str = "explanations"
) -> Path:
    """Write <name>.json and <name>.md in slide order; return the .md path."""
    ordered = [explanations[i] for i in sorted(explanations)]  # threads finish in any order
    data = [e.model_dump() for e in ordered]
    (out_dir / f"{name}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md_path = out_dir / f"{name}.md"
    md_path.write_text(explanations_markdown(ordered), encoding="utf-8")
    return md_path


def main() -> None:
    parser = argparse.ArgumentParser(description="General Explainer: explain every slide of a PDF")
    parser.add_argument("pdf", help="path to the PDF deck")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    slides = extract_pdf(args.pdf, out_dir)
    tracker = CostTracker()
    client = LLMClient(tracker)
    deck_map = load_or_map(client, slides, out_dir / "deck_map.json")

    start = time.perf_counter()
    explanations = explain_all(client, slides, deck_map)
    seconds = time.perf_counter() - start

    md_path = save_explanations(explanations, out_dir)
    tracker.save(out_dir / "explain_cost.json")

    failed = sorted({s.index for s in slides} - set(explanations))
    status = f", failed: {failed}" if failed else ""
    print(f"{len(explanations)}/{len(slides)} slides explained{status}")
    print(f"cost ${tracker.total_usd:.3f} | {seconds:.0f}s | -> {md_path}")


if __name__ == "__main__":
    main()
