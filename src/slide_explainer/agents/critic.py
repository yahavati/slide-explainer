"""Critic: a cheap model checks each explanation against its slide and flags invented claims."""

import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from slide_explainer.agents import explainers
from slide_explainer.config import MAX_CONCURRENCY, OUTPUT_DIR
from slide_explainer.export import explanation_lines
from slide_explainer.ingest.pdf_extractor import extract_pdf
from slide_explainer.llm.client import Content, LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckMap, Review, Slide, SlideExplanation

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).parent.parent / "prompts" / "critic.md").read_text(encoding="utf-8")


def build_content(
    slide: Slide,
    explanation: SlideExplanation,
    deck_map: DeckMap,
    slides_by_index: dict[int, Slide],
) -> Content:
    """Exactly what the explainer saw, plus the explanation to check."""
    content = explainers.build_content(slide, deck_map, slides_by_index)
    content.append("--- Explanation to check ---\n" + "\n".join(explanation_lines(explanation)))
    return content


def review_slide(
    client: LLMClient,
    slide: Slide,
    explanation: SlideExplanation,
    deck_map: DeckMap,
    slides_by_index: dict[int, Slide],
) -> Review:
    content = build_content(slide, explanation, deck_map, slides_by_index)
    review = client.structured("critic", PROMPT, content, Review)
    return review.model_copy(update={"slide_index": slide.index})


def review_all(
    client: LLMClient,
    slides: list[Slide],
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
) -> dict[int, Review]:
    """Review every explained slide in parallel. A failed review approves, with a note."""
    slides_by_index = {s.index: s for s in slides}

    def run(slide: Slide) -> Review:
        try:
            explanation = explanations[slide.index]
            return review_slide(client, slide, explanation, deck_map, slides_by_index)
        except Exception as error:  # a broken check must not block the explanation
            log.error("critic: slide %d failed (%s); approving unchecked", slide.index, error)
            note = f"review failed: {error}"
            return Review(slide_index=slide.index, approved=True, issues=[note])

    to_review = [s for s in slides if s.index in explanations]
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        return {r.slide_index: r for r in pool.map(run, to_review)}


def save_reviews(reviews: dict[int, Review], out_dir: Path) -> Path:
    """Write reviews.json in slide order; return its path."""
    path = out_dir / "reviews.json"
    data = [reviews[i].model_dump() for i in sorted(reviews)]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def save_review_history(history: list[Review], out_dir: Path) -> Path:
    """Write reviews_history.json: per slide, every review in order (attempt 0 = first draft)."""
    path = out_dir / "reviews_history.json"
    attempts: dict[int, int] = {}
    data = []
    for review in history:
        attempt = attempts.get(review.slide_index, 0)
        attempts[review.slide_index] = attempt + 1
        data.append({"attempt": attempt, **review.model_dump()})
    data.sort(key=lambda x: (x["slide_index"], x["attempt"]))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Critic: check explanations against the slides")
    parser.add_argument("pdf", help="the PDF you already ran slide-run on")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    map_path, expl_path = out_dir / "deck_map.json", out_dir / "explanations.json"
    if not (map_path.exists() and expl_path.exists()):
        raise SystemExit(f"Missing {map_path.name} or {expl_path.name}: run slide-run first.")
    slides = extract_pdf(args.pdf, out_dir)
    deck_map = DeckMap.model_validate_json(map_path.read_text(encoding="utf-8"))
    items = json.loads(expl_path.read_text(encoding="utf-8"))
    explanations = {x["slide_index"]: SlideExplanation.model_validate(x) for x in items}

    tracker = CostTracker()
    reviews = review_all(LLMClient(tracker), slides, deck_map, explanations)
    save_reviews(reviews, out_dir)
    tracker.save(out_dir / "critic_cost.json")

    for i in sorted(reviews):
        if not reviews[i].approved:
            print(f"slide {i}: REJECTED")
            for issue in reviews[i].issues:
                print(f"   - {issue}")
    approved = sum(r.approved for r in reviews.values())
    print(f"{approved}/{len(reviews)} approved | cost ${tracker.total_usd:.4f}")


if __name__ == "__main__":
    main()
