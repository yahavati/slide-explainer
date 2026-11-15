import json
import logging

from slide_explainer.agents import explainers, mapper, router, summarizer
from slide_explainer.graph import run_pipeline
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from tests.test_extractor import make_pdf
from tests.test_mapper import make_map

MAP_JSON = make_map([(1, 2), (3, 3)]).model_dump_json()  # 2 sections for a 3-slide deck
ROUTE_JSON = json.dumps({"slide_index": 0, "slide_type": "text", "confidence": 0.9})
EXPLANATION_JSON = json.dumps(
    {
        "slide_index": 0,
        "title": "T",
        "explanation": "Fake explanation.",
        "key_points": [],
        "terms": {},
    }
)
SUMMARY = "## S1\nA summary."


class PipelineProvider:
    """Fake LLM that answers as each agent, recognized by its system prompt."""

    def __init__(self, fail_on_slide: int | None = None) -> None:
        self.fail_on_slide = fail_on_slide
        self.calls: list[tuple[str, str]] = []  # (agent, content text), in call order

    def generate(self, cfg, system, content) -> LLMResponse:
        text = "\n".join(map(str, content))
        if mapper.PROMPT in system:
            agent, answer = "mapper", MAP_JSON
        elif router.PROMPT in system:
            agent, answer = "router", ROUTE_JSON
        elif explainers.PROMPT in system:  # the specialized prompts start with it too
            agent, answer = "explainer", EXPLANATION_JSON
            if f"--- Slide {self.fail_on_slide} to explain" in text:
                raise RuntimeError("simulated API failure")
        else:
            assert summarizer.PROMPT in system
            agent, answer = "summarizer", SUMMARY
        self.calls.append((agent, text))
        return LLMResponse(answer, "claude-opus-5-5", Usage(100, 50))


def test_pipeline_fills_every_field(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    tracker = CostTracker()

    state = run_pipeline(pdf, tmp_path / "out", LLMClient(tracker, PipelineProvider()))

    assert [s.index for s in state.slides] == [1, 2, 3]
    assert state.deck_map.deck_title == "Deck"
    assert sorted(state.routes) == [1, 2, 3]
    assert sorted(state.explanations) == [1, 2, 3]
    assert state.summary == SUMMARY
    assert state.cost_usd == tracker.total_usd > 0


def test_nodes_run_in_order_and_pass_data(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    provider = PipelineProvider()

    run_pipeline(pdf, tmp_path / "out", LLMClient(CostTracker(), provider))

    agents = [agent for agent, _ in provider.calls]
    assert agents == ["mapper"] + ["router"] * 3 + ["explainer"] * 3 + ["summarizer"]
    assert "Fake explanation." in provider.calls[-1][1]  # summarizer got the explanations


def test_one_failing_slide_still_reaches_the_summary(tmp_path, caplog):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    client = LLMClient(CostTracker(), PipelineProvider(fail_on_slide=2))

    with caplog.at_level(logging.ERROR):
        state = run_pipeline(pdf, tmp_path / "out", client)

    assert sorted(state.explanations) == [1, 3]
    assert state.summary == SUMMARY
    assert "slide 2 failed" in caplog.text
