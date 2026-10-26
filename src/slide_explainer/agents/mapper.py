"""Deck Mapper: reads the whole deck once and returns the DeckMap every later agent uses."""

import argparse
from pathlib import Path

from slide_explainer.config import MAPPER_IMAGE_MAX_EDGE, OUTPUT_DIR
from slide_explainer.ingest.pdf_extractor import extract_pdf
from slide_explainer.llm.client import Content, LLMClient, SmallImage
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckMap, Slide

PROMPT = (Path(__file__).parent.parent / "prompts" / "mapper.md").read_text(encoding="utf-8")


def build_content(slides: list[Slide]) -> Content:
    """Slide count, then each slide's text and one small overview image (its last page)."""
    content: Content = [f"The deck has {len(slides)} slides."]
    for slide in slides:
        content.append(f"--- Slide {slide.index} ---\n{slide.raw_text}")
        content.append(SmallImage(Path(slide.image_path), MAPPER_IMAGE_MAX_EDGE))
    return content


def map_deck(client: LLMClient, slides: list[Slide]) -> DeckMap:
    return client.structured("mapper", PROMPT, build_content(slides), DeckMap)


def main() -> None:
    parser = argparse.ArgumentParser(description="Deck Mapper: build the DeckMap for a PDF")
    parser.add_argument("pdf", help="path to the PDF deck")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    slides = extract_pdf(args.pdf, out_dir)
    tracker = CostTracker()
    deck_map = map_deck(LLMClient(tracker), slides)

    (out_dir / "deck_map.json").write_text(deck_map.model_dump_json(indent=2), encoding="utf-8")
    for s in deck_map.sections:
        print(f"{s.first_slide:>2}-{s.last_slide:<2} {s.title}")
    print(f"{len(deck_map.key_concepts)} concepts | cost ${tracker.total_usd:.3f}")


if __name__ == "__main__":
    main()
