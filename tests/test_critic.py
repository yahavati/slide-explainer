import json
import logging

from slide_explainer.agents import explainers
from slide_explainer.agents.critic import build_content, review_all, review_slide
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import SlideExplanation
from tests.test_explainers import BY_INDEX, DECK_MAP, SLIDES
from tests.test_llm_client import FakeProvider

REJECTION = json.dumps(
    {"slide_index": 99, "approved": False, "issues": ["says h(B)=4; slide shows 13"]}
)
APPROVAL = json.dumps({"slide_index": 0, "approved": True, "issues": []})


def explanation(i: int) -> SlideExplanation:
    return SlideExplanation(
        slide_index=i, title=f"Title {i}", explanation=f"Explains {i}.", key_points=[], terms={}
    )


class CheckingProvider:
    """Thread-safe fake critic: approves, or fails for one chosen slide."""

    def __init__(self, fail_on_slide: int | None = None) -> None:
        self.fail_on_slide = fail_on_slide
        self.checked: list[str] = []

    def generate(self, cfg, system, content) -> LLMResponse:
        self.checked.append(content[-1])  # the explanation block
        if f"Explains {self.fail_on_slide}." in content[-1]:
            raise RuntimeError("simulated API failure")
        return LLMResponse(APPROVAL, "claude-haiku-5-5", Usage(1000, 20))


def test_build_content_is_explainer_input_plus_the_explanation():
    content = build_content(SLIDES[2], explanation(3), DECK_MAP, BY_INDEX)
    assert content[:-1] == explainers.build_content(SLIDES[2], DECK_MAP, BY_INDEX)
    assert content[-1].startswith("--- Explanation to check ---\n## Slide 3: Title 3")
    assert "Explains 3." in content[-1]


def test_review_slide_uses_critic_settings_and_real_slide_index():
    provider = FakeProvider(REJECTION, model="claude-haiku-5-5")

    review = review_slide(
        LLMClient(CostTracker(), provider), SLIDES[2], explanation(3), DECK_MAP, BY_INDEX
    )

    assert review.slide_index == 3  # the model said 99
    assert not review.approved
    assert review.issues == ["says h(B)=4; slide shows 13"]
    cfg, system, _ = provider.calls[0]
    assert cfg.model == "claude-haiku-5-5"
    assert cfg.effort == "low"
    assert "faithfulness" in system


def test_review_all_skips_slides_without_an_explanation():
    provider = CheckingProvider()
    explanations = {1: explanation(1), 3: explanation(3)}  # slide 2 failed in the explainer

    reviews = review_all(LLMClient(CostTracker(), provider), SLIDES, DECK_MAP, explanations)

    assert sorted(reviews) == [1, 3]
    assert len(provider.checked) == 2


def test_failed_review_approves_with_a_note(caplog):
    client = LLMClient(CostTracker(), CheckingProvider(fail_on_slide=1))
    explanations = {1: explanation(1), 3: explanation(3)}

    with caplog.at_level(logging.ERROR):
        reviews = review_all(client, SLIDES, DECK_MAP, explanations)

    assert reviews[1].approved
    assert reviews[1].issues[0].startswith("review failed")
    assert reviews[3].issues == []  # the other slide is unaffected
    assert "slide 1 failed" in caplog.text
