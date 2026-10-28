import logging
from pathlib import Path

from slide_explainer.agents.mapper import build_content, load_or_map, map_deck, repair
from slide_explainer.llm.client import LLMClient, SmallImage
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import Concept, DeckMap, Section, Slide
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


def make_map(sections, roles=None, depends_on=None, concepts=None) -> DeckMap:
    """A small DeckMap for repair tests; sections are (first, last) pairs."""
    return DeckMap(
        deck_title="Deck",
        main_topic="Topic",
        audience_level="intro",
        sections=[
            Section(title=f"S{first}", first_slide=first, last_slide=last, summary="")
            for first, last in sections
        ],
        key_concepts=concepts or [],
        slide_roles=roles if roles is not None else {i: "other" for i in range(1, 15)},
        depends_on=depends_on or {},
    )


def ranges(deck_map: DeckMap) -> list[tuple[int, int]]:
    return [(s.first_slide, s.last_slide) for s in deck_map.sections]


def test_repair_leaves_a_clean_map_unchanged(caplog):
    clean = make_map(
        [(1, 7), (8, 14)], depends_on={9: [3]}, concepts=[Concept(name="h", defined_on_slide=3)]
    )
    with caplog.at_level(logging.WARNING):
        repaired = repair(clean.model_copy(deep=True), 14)
    assert repaired == clean
    assert caplog.records == []  # good maps are never "fixed"


def test_repair_gives_missing_roles_other():
    roles = {i: "example" for i in range(1, 14)}  # slide 14 missing
    assert repair(make_map([(1, 14)], roles=roles), 14).slide_roles[14] == "other"


def test_repair_drops_self_and_later_dependencies():
    repaired = repair(make_map([(1, 14)], depends_on={5: [2, 5, 9]}), 14)
    assert repaired.depends_on[5] == [2]


def test_repair_fixes_section_gaps_and_overlaps():
    repaired = repair(make_map([(1, 3), (4, 7), (9, 11), (10, 14)]), 14)
    assert ranges(repaired) == [(1, 3), (4, 8), (9, 9), (10, 14)]


def test_repair_without_sections_makes_one_section():
    assert ranges(repair(make_map([]), 14)) == [(1, 14)]


def test_repair_drops_concepts_on_missing_slides():
    concepts = [Concept(name="ok", defined_on_slide=3), Concept(name="bad", defined_on_slide=99)]
    repaired = repair(make_map([(1, 14)], concepts=concepts), 14)
    assert [c.name for c in repaired.key_concepts] == ["ok"]


def test_load_or_map_reuses_saved_map_without_calling_the_model(tmp_path):
    path = tmp_path / "deck_map.json"
    path.write_text(DECK_MAP_JSON, encoding="utf-8")
    tracker = CostTracker()
    client = LLMClient(tracker, FakeProvider())  # no answers: any model call would crash

    deck_map = load_or_map(client, SLIDES, path)

    assert deck_map.deck_title == "Practice 2: Informed Search"
    assert tracker.records == []  # free: nothing was sent to the model


def test_load_or_map_builds_and_saves_a_new_map(tmp_path):
    path = tmp_path / "deck_map.json"
    tracker = CostTracker()

    load_or_map(LLMClient(tracker, FakeProvider(DECK_MAP_JSON)), SLIDES, path)

    assert len(tracker.records) == 1
    assert path.is_file()  # saved for the next run
