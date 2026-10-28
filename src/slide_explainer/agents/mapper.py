"""Deck Mapper: reads the whole deck once and returns the DeckMap every later agent uses."""

import argparse
import logging
from pathlib import Path

from slide_explainer.config import MAPPER_IMAGE_MAX_EDGE, OUTPUT_DIR
from slide_explainer.ingest.pdf_extractor import extract_pdf
from slide_explainer.llm.client import Content, LLMClient, SmallImage
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckMap, Section, Slide

log = logging.getLogger(__name__)

PROMPT = (Path(__file__).parent.parent / "prompts" / "mapper.md").read_text(encoding="utf-8")


def build_content(slides: list[Slide]) -> Content:
    """Slide count, then each slide's text and one small overview image (its last page)."""
    content: Content = [f"The deck has {len(slides)} slides."]
    for slide in slides:
        content.append(f"--- Slide {slide.index} ---\n{slide.raw_text}")
        content.append(SmallImage(Path(slide.image_path), MAPPER_IMAGE_MAX_EDGE))
    return content


def map_deck(client: LLMClient, slides: list[Slide]) -> DeckMap:
    deck_map = client.structured("mapper", PROMPT, build_content(slides), DeckMap)
    return repair(deck_map, len(slides))


def load_or_map(client: LLMClient, slides: list[Slide], path: Path) -> DeckMap:
    """Reuse a saved map (free) if there is one; otherwise run the mapper and save its map."""
    if path.exists():
        print(f"Using existing map: {path}")
        saved = DeckMap.model_validate_json(path.read_text(encoding="utf-8"))
        return repair(saved, len(slides))
    deck_map = map_deck(client, slides)
    path.write_text(deck_map.model_dump_json(indent=2), encoding="utf-8")
    return deck_map


def repair(deck_map: DeckMap, n_slides: int) -> DeckMap:
    """Fix mistakes that code can fix safely, and log each fix."""
    for i in range(1, n_slides + 1):
        if i not in deck_map.slide_roles:
            log.warning("mapper: slide %d had no role; set to 'other'", i)
            deck_map.slide_roles[i] = "other"

    for i, deps in deck_map.depends_on.items():
        valid = [d for d in deps if 1 <= d < i]
        if valid != deps:
            log.warning("mapper: slide %d depends_on %s -> %s", i, deps, valid)
            deck_map.depends_on[i] = valid

    kept = [c for c in deck_map.key_concepts if 1 <= c.defined_on_slide <= n_slides]
    if len(kept) != len(deck_map.key_concepts):
        dropped = len(deck_map.key_concepts) - len(kept)
        log.warning("mapper: dropped %d concepts with an invalid slide", dropped)
        deck_map.key_concepts = kept

    deck_map.sections = _fix_sections(deck_map, n_slides)
    return deck_map


def _fix_sections(deck_map: DeckMap, n_slides: int) -> list[Section]:
    """Make sections cover slides 1..n exactly once. Each section keeps its own start slide."""
    sections = sorted(deck_map.sections, key=lambda s: s.first_slide)
    if not sections:
        log.warning("mapper: no sections; using one section for the whole deck")
        return [
            Section(
                title=deck_map.deck_title,
                first_slide=1,
                last_slide=n_slides,
                summary=deck_map.main_topic,
            )
        ]

    fixed: list[Section] = []
    for k, s in enumerate(sections):
        first = s.first_slide if fixed else 1
        last = sections[k + 1].first_slide - 1 if k + 1 < len(sections) else n_slides
        if first > last:
            log.warning("mapper: dropped section %r (no slides left for it)", s.title)
            continue
        if (first, last) != (s.first_slide, s.last_slide):
            log.warning(
                "mapper: section %r %d-%d -> %d-%d",
                s.title,
                s.first_slide,
                s.last_slide,
                first,
                last,
            )
        fixed.append(s.model_copy(update={"first_slide": first, "last_slide": last}))
    return fixed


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
