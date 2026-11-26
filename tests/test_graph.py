import json
import logging
import re

from slide_explainer.agents import critic, explainers, mapper, quiz, router, summarizer, transitions
from slide_explainer.agents.critic import save_review_history
from slide_explainer.graph import deck_warnings, run_pipeline
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from tests.test_extractor import make_pdf
from tests.test_mapper import make_map

ROLES = {1: "definition", 2: "example", 3: "other"}  # section 1 gets 1 quiz question
MAP_JSON = make_map([(1, 2), (3, 3)], roles=ROLES).model_dump_json()  # 2 sections, 3 slides
QUIZ_JSON = json.dumps(
    {
        "questions": [
            {
                "question": "Q?",
                "options": ["a", "b", "c", "d"],
                "answer_index": 0,
                "source_slides": [1],
            }
        ]
    }
)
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
APPROVED = json.dumps({"slide_index": 0, "approved": True, "issues": []})
REJECTED = json.dumps({"slide_index": 0, "approved": False, "issues": ["invented claim"]})


class PipelineProvider:
    """Fake LLM that answers as each agent, recognized by its system prompt."""

    def __init__(
        self,
        fail_on_slide: int | None = None,
        reject: dict[int, int] | None = None,
        fail_quiz: bool = False,
    ) -> None:
        self.fail_on_slide = fail_on_slide
        self.fail_quiz = fail_quiz
        self.reject = dict(reject or {})  # slide -> how many more times the critic rejects it
        self.calls: list[tuple[str, str]] = []  # (agent, content text), in call order

    def generate(self, cfg, system, content) -> LLMResponse:
        text = "\n".join(map(str, content))
        if mapper.PROMPT in system:
            agent, answer = "mapper", MAP_JSON
        elif router.PROMPT in system:
            agent, answer = "router", ROUTE_JSON
        elif critic.PROMPT in system:
            agent, answer = "critic", APPROVED
            slide = int(re.search(r"## Slide (\d+):", content[-1]).group(1))
            if self.reject.get(slide, 0) > 0:  # one critic call per slide per round: no race
                self.reject[slide] -= 1
                answer = REJECTED
        elif transitions.PROMPT in system:
            agent = "transition"  # answer exactly the requested items, so nothing is retried
            wanted = re.findall(r"- before slide (\d+) \|", content[-1])
            items = [{"before_slide": int(i), "text": "Bridge."} for i in wanted]
            answer = json.dumps({"transitions": items})
        elif explainers.PROMPT in system:  # the specialized prompts start with it too
            agent, answer = "explainer", EXPLANATION_JSON
            if "Issues to fix:" in text:  # a rewrite: different text, to tell it from the first
                answer = EXPLANATION_JSON.replace("Fake explanation.", "Fixed explanation.")
            if f"--- Slide {self.fail_on_slide} to explain" in text:
                raise RuntimeError("simulated API failure")
        elif quiz.PROMPT in system:
            agent, answer = "quiz", QUIZ_JSON
            if self.fail_quiz:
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
    assert sorted(state.transitions) == [1, 2, 3, 4]  # intro, before 2, before 3, outro
    assert all(t.text == "Bridge." for t in state.transitions.values())
    assert state.summary == SUMMARY
    assert [q.question for q in state.quiz] == ["Q?"]
    assert state.first_pass == state.explanations  # nothing rejected: no rewrite
    assert state.cost_usd == tracker.total_usd > 0


def test_nodes_run_in_order_and_pass_data(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    provider = PipelineProvider()

    run_pipeline(pdf, tmp_path / "out", LLMClient(CostTracker(), provider))

    agents = [agent for agent, _ in provider.calls]
    first_pass = ["mapper"] + ["router"] * 3 + ["explainer"] * 3 + ["critic"] * 3
    # all approved: no retry; 4 transition groups: intro | section 1 | section 2 | outro
    assert agents == first_pass + ["transition"] * 4 + ["summarizer", "quiz"]
    assert "Fake explanation." in provider.calls[-2][1]  # summarizer got the explanations
    assert SUMMARY in provider.calls[-1][1]  # quiz got the summary


def test_one_failing_slide_still_reaches_the_summary(tmp_path, caplog):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    client = LLMClient(CostTracker(), PipelineProvider(fail_on_slide=2))

    with caplog.at_level(logging.ERROR):
        state = run_pipeline(pdf, tmp_path / "out", client)

    assert sorted(state.explanations) == [1, 3]
    assert state.summary == SUMMARY
    assert "slide 2 failed" in caplog.text
    assert deck_warnings(state) == ["1 slide has no explanation (slide 2)."]


def test_failed_quiz_still_finishes(tmp_path, caplog):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    client = LLMClient(CostTracker(), PipelineProvider(fail_quiz=True))

    with caplog.at_level(logging.ERROR):
        state = run_pipeline(pdf, tmp_path / "out", client)

    assert state.summary == SUMMARY
    assert state.quiz == []
    assert "quiz failed" in caplog.text
    assert deck_warnings(state) == ["The quiz could not be written."]


def test_failed_summary_and_transitions_keep_the_explanations(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("model is down")

    monkeypatch.setattr("slide_explainer.graph.summarize", broken)
    monkeypatch.setattr("slide_explainer.graph.write_all", broken)
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)

    state = run_pipeline(pdf, tmp_path / "out", LLMClient(CostTracker(), PipelineProvider()))

    assert sorted(state.explanations) == [1, 2, 3] and state.quiz  # the rest still ran
    assert state.summary is None and state.transitions == {}
    assert deck_warnings(state) == [
        "The transitions between slides could not be written.",
        "The summary could not be written.",
    ]


def test_rejected_slide_is_rewritten_once_then_approved(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    provider = PipelineProvider(reject={2: 1})

    state = run_pipeline(pdf, tmp_path / "out", LLMClient(CostTracker(), provider))

    agents = [agent for agent, _ in provider.calls]
    first_pass = ["mapper"] + ["router"] * 3 + ["explainer"] * 3 + ["critic"] * 3
    retry = ["explainer", "critic"]
    assert agents == first_pass + retry + ["transition"] * 4 + ["summarizer", "quiz"]
    rewrite = provider.calls[len(first_pass)][1]  # the first call after the first pass
    assert "Issues to fix:\n- invented claim" in rewrite
    assert state.retries == {2: 1}
    assert all(r.approved for r in state.reviews.values())
    # the first pass keeps the original: the "without critic" system for the eval
    assert state.first_pass[2].explanation == "Fake explanation."
    assert state.explanations[2].explanation == "Fixed explanation."
    assert state.first_pass[1] == state.explanations[1]  # not rejected: the same


def test_always_rejected_slide_stops_after_two_retries(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    provider = PipelineProvider(reject={2: 99})

    state = run_pipeline(pdf, tmp_path / "out", LLMClient(CostTracker(), provider))

    assert state.retries == {2: 2}
    assert not state.reviews[2].approved  # kept, but marked
    assert state.summary == SUMMARY  # the pipeline still finishes


def test_review_history_keeps_the_rejection_that_caused_a_retry(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    provider = PipelineProvider(reject={2: 1})

    state = run_pipeline(pdf, tmp_path / "out", LLMClient(CostTracker(), provider))
    save_review_history(state.review_history, tmp_path)

    history = json.loads((tmp_path / "reviews_history.json").read_text(encoding="utf-8"))
    slide_2 = [(h["attempt"], h["approved"], h["issues"]) for h in history if h["slide_index"] == 2]
    assert slide_2 == [(0, False, ["invented claim"]), (1, True, [])]
    assert len(history) == 4  # 3 first reviews + 1 re-check
