import json
import logging
from pathlib import Path

from slide_explainer.agents.router import build_content, route_all, route_slide, uses_walkthrough
from slide_explainer.llm.client import LLMClient, LLMResponse, SmallImage
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import RouteDecision, Slide
from tests.test_llm_client import FakeProvider

ANSWER = json.dumps({"slide_index": 99, "slide_type": "formula", "confidence": 0.9})

SLIDES = [
    Slide(index=1, image_path="p1.png", raw_text="Informed Search"),
    Slide(index=2, image_path="p5.png", raw_text="GBFS run", is_walkthrough=True),
    Slide(index=3, image_path="p6.png", raw_text="h(s) <= h*(s)"),
]


class SameAnswerProvider:
    """Thread-safe fake: always returns ANSWER, or fails for one chosen slide."""

    def __init__(self, fail_on_slide: int | None = None) -> None:
        self.fail_on_slide = fail_on_slide
        self.slides_sent: list[str] = []

    def generate(self, cfg, system, content) -> LLMResponse:
        self.slides_sent.append(content[0])
        if content[0].startswith(f"--- Slide {self.fail_on_slide} ---"):
            raise RuntimeError("simulated API failure")
        return LLMResponse(ANSWER, "claude-haiku-5-5", Usage(1000, 20))


def test_build_content_is_text_and_one_small_image():
    assert build_content(SLIDES[2]) == [
        "--- Slide 3 ---\nh(s) <= h*(s)",
        SmallImage(Path("p6.png"), 768),
    ]


def test_route_slide_uses_router_settings_and_real_slide_index():
    provider = FakeProvider(ANSWER, model="claude-haiku-5-5")

    decision = route_slide(LLMClient(CostTracker(), provider), SLIDES[2])

    assert decision.slide_index == 3  # the model said 99
    assert decision.slide_type == "formula"
    cfg, system, _ = provider.calls[0]
    assert cfg.model == "claude-haiku-5-5"
    assert cfg.effort == "low"
    assert "classify one lecture slide" in system


def test_route_all_labels_every_slide_including_walkthroughs():
    provider = SameAnswerProvider()

    routes = route_all(LLMClient(CostTracker(), provider), SLIDES)

    assert sorted(routes) == [1, 2, 3]
    assert len(provider.slides_sent) == 3


def test_walkthrough_needs_both_the_flag_and_a_diagram():
    def route(slide_type):
        return RouteDecision(slide_index=1, slide_type=slide_type, confidence=0.9)

    flagged, plain = SLIDES[1], SLIDES[0]
    assert uses_walkthrough(flagged, route("diagram"))
    assert not uses_walkthrough(flagged, route("code"))  # e.g. callouts appearing on code
    assert not uses_walkthrough(plain, route("diagram"))  # a still diagram


def test_failing_slide_falls_back_to_text(caplog):
    client = LLMClient(CostTracker(), SameAnswerProvider(fail_on_slide=1))

    with caplog.at_level(logging.ERROR):
        routes = route_all(client, SLIDES)

    assert routes[1].slide_type == "text"
    assert routes[1].confidence == 0.0
    assert routes[3].slide_type == "formula"  # the other slide is unaffected
    assert "slide 1 failed" in caplog.text
