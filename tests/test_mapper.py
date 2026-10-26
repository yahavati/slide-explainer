from pathlib import Path

from slide_explainer.agents.mapper import build_content, map_deck
from slide_explainer.llm.client import LLMClient, SmallImage
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckMap, Slide
from tests.test_llm_client import FakeProvider
from tests.test_schemas import DECK_MAP_JSON

SLIDES = [
    Slide(index=1, image_path="p1.png", raw_text="Informed Search"),
    Slide(index=2, image_path="p4.png", raw_text="Run example", step_image_paths=["p2.png"]),
]


def test_build_content_has_count_text_and_one_small_image_per_slide():
    content = build_content(SLIDES)
    assert content == [
        "The deck has 2 slides.",
        "--- Slide 1 ---\nInformed Search",
        SmallImage(Path("p1.png"), 768),
        "--- Slide 2 ---\nRun example",
        SmallImage(Path("p4.png"), 768),  # the slide's last page, not every step image
    ]


def test_map_deck_returns_deck_map_and_uses_mapper_prompt():
    provider = FakeProvider(DECK_MAP_JSON)

    deck_map = map_deck(LLMClient(CostTracker(), provider), SLIDES)

    assert isinstance(deck_map, DeckMap)
    assert deck_map.deck_title == "Practice 2: Informed Search"
    cfg, system, _ = provider.calls[0]
    assert "mapping a lecture slide deck" in system
    assert cfg.effort == "high"  # mapper settings from config.AGENT_MODELS
