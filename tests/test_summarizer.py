from slide_explainer.agents.summarizer import build_content, summarize
from slide_explainer.llm.client import LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import SlideExplanation
from tests.test_llm_client import FakeProvider
from tests.test_mapper import make_map

DECK_MAP = make_map([(1, 2), (3, 3)])  # sections "S1" (slides 1-2) and "S3" (slide 3)


def explanation(i: int) -> SlideExplanation:
    return SlideExplanation(
        slide_index=i, title=f"Title {i}", explanation=f"Explains {i}.", key_points=[], terms={}
    )


# Slide 2 is missing, as if it failed in the explainer.
EXPLANATIONS = {1: explanation(1), 3: explanation(3)}


def test_build_content_groups_by_section_and_skips_missing_slides():
    content = build_content(DECK_MAP, EXPLANATIONS)
    assert content[0].startswith("Deck: Deck (intro level)")
    assert content[1].startswith("=== Section: S1 (slides 1-2) ===")
    assert "--- Slide 1: Title 1 ---\nExplains 1." in content[1]
    assert "Slide 2" not in content[1]  # skipped, no crash
    assert content[2].startswith("=== Section: S3 (slides 3-3) ===")
    assert "--- Slide 3: Title 3 ---" in content[2]


def test_build_content_is_text_only():
    assert all(isinstance(part, str) for part in build_content(DECK_MAP, EXPLANATIONS))


def test_summarize_uses_summarizer_settings_and_strips_text():
    provider = FakeProvider("\n## S1\nA summary.\n\n")
    summary = summarize(LLMClient(CostTracker(), provider), DECK_MAP, EXPLANATIONS)
    assert summary == "## S1\nA summary."
    cfg, system, _ = provider.calls[0]
    assert cfg.model == "claude-opus-5-5"
    assert cfg.effort == "medium"
    assert "summary of a lecture deck" in system
