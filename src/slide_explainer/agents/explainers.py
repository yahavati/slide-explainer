"""General Explainer: explains one slide using the deck map; all slides run in parallel."""

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from slide_explainer.config import MAX_CONCURRENCY
from slide_explainer.llm.client import Content, LLMClient
from slide_explainer.schemas import DeckMap, Slide, SlideExplanation

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).parent.parent / "prompts" / "explainer.md").read_text(encoding="utf-8")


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


def explain_slide(
    client: LLMClient, slide: Slide, deck_map: DeckMap, slides_by_index: dict[int, Slide]
) -> SlideExplanation:
    content = build_content(slide, deck_map, slides_by_index)
    explanation = client.structured("explainer", PROMPT, content, SlideExplanation)
    # We know which slide we asked about; don't trust the model's number.
    return explanation.model_copy(update={"slide_index": slide.index})


def explain_all(
    client: LLMClient, slides: list[Slide], deck_map: DeckMap
) -> dict[int, SlideExplanation]:
    """Explain every slide in parallel. Failed slides are logged and left out of the result."""
    slides_by_index = {s.index: s for s in slides}

    def run(slide: Slide) -> tuple[int, SlideExplanation | None]:
        try:
            return slide.index, explain_slide(client, slide, deck_map, slides_by_index)
        except Exception as error:  # one bad slide must not lose the other paid explanations
            log.error("explainer: slide %d failed: %s", slide.index, error)
            return slide.index, None

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        results = list(pool.map(run, slides))
    return {index: e for index, e in results if e is not None}
