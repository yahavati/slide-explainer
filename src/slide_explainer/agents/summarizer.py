"""Summarizer: deck map + all explanations -> one connected summary, organized by section."""

import argparse
import json
from pathlib import Path

from slide_explainer.config import OUTPUT_DIR
from slide_explainer.llm.client import Content, LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckMap, SlideExplanation

PROMPT = (Path(__file__).parent.parent / "prompts" / "summarizer.md").read_text(encoding="utf-8")


def build_content(deck_map: DeckMap, explanations: dict[int, SlideExplanation]) -> Content:
    """Text only: a deck header, then one block per section with its slides' explanations."""
    header = (
        f"Deck: {deck_map.deck_title} ({deck_map.audience_level} level)\n"
        f"Topic: {deck_map.main_topic}"
    )
    content: Content = [header]
    for section in deck_map.sections:
        span = f"slides {section.first_slide}-{section.last_slide}"
        parts = [f"=== Section: {section.title} ({span}) ===\n{section.summary}"]
        for i in range(section.first_slide, section.last_slide + 1):
            if i in explanations:  # a slide that failed in the explainer is skipped
                e = explanations[i]
                text = "\n".join([e.explanation, *e.step_notes])
                parts.append(f"--- Slide {i}: {e.title} ---\n{text}")
        content.append("\n\n".join(parts))
    return content


def summarize(
    client: LLMClient, deck_map: DeckMap, explanations: dict[int, SlideExplanation]
) -> str:
    return client.complete("summarizer", PROMPT, build_content(deck_map, explanations)).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarizer: one connected summary of a deck")
    parser.add_argument("pdf", help="the PDF you already ran slide-explain on")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    map_path, expl_path = out_dir / "deck_map.json", out_dir / "explanations.json"
    if not (map_path.exists() and expl_path.exists()):
        raise SystemExit(
            f"Missing {map_path.name} or {expl_path.name}: run slide-map and slide-explain first."
        )
    deck_map = DeckMap.model_validate_json(map_path.read_text(encoding="utf-8"))
    items = json.loads(expl_path.read_text(encoding="utf-8"))
    explanations = {x["slide_index"]: SlideExplanation.model_validate(x) for x in items}

    tracker = CostTracker()
    summary = summarize(LLMClient(tracker), deck_map, explanations)

    (out_dir / "summary.md").write_text(summary, encoding="utf-8")
    tracker.save(out_dir / "summary_cost.json")
    words = len(summary.split())
    print(f"summary: {words} words | cost ${tracker.total_usd:.3f} | -> {out_dir / 'summary.md'}")


if __name__ == "__main__":
    main()
