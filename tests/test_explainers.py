import json
import logging
from pathlib import Path

from slide_explainer.agents.explainers import (
    build_content,
    deck_context,
    explain_all,
    explain_slide,
    explainer_kind,
    save_explanations,
)
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import Review, RouteDecision, Slide
from tests.test_llm_client import FakeProvider
from tests.test_mapper import make_map

ANSWER = json.dumps(
    {
        "slide_index": 99,  # deliberately wrong: explain_slide must overwrite it
        "title": "T",
        "explanation": "E",
        "key_points": ["k"],
        "terms": {},
    }
)

SLIDES = [
    Slide(index=1, image_path="p1.png", raw_text="Intro text"),
    Slide(index=2, image_path="p2.png", raw_text="Definition text"),
    Slide(index=3, image_path="b.png", raw_text="Run", step_image_paths=["a.png", "b.png"]),
]
BY_INDEX = {s.index: s for s in SLIDES}
DECK_MAP = make_map(
    [(1, 2), (3, 3)],
    roles={1: "intro", 2: "definition", 3: "example"},
    depends_on={3: [1]},
)


class SameAnswerProvider:
    """Thread-safe fake: always returns ANSWER, or fails for one chosen slide."""

    def __init__(self, fail_on_slide: int | None = None) -> None:
        self.fail_on_slide = fail_on_slide

    def generate(self, cfg, system, content) -> LLMResponse:
        if f"--- Slide {self.fail_on_slide} to explain" in "\n".join(map(str, content)):
            raise RuntimeError("simulated API failure")
        return LLMResponse(ANSWER, "claude-opus-5-5", Usage(100, 50))


def test_deck_context_marks_current_section_and_role():
    context = deck_context(SLIDES[2], DECK_MAP, 3)
    assert "> 3-3 S3" in context  # current section
    assert "  1-2 S1" in context  # other section, no marker
    assert "slide 3 of 3, role: example" in context


def test_build_content_order():
    content = build_content(SLIDES[2], DECK_MAP, BY_INDEX)
    assert content == [
        deck_context(SLIDES[2], DECK_MAP, 3),
        "--- Earlier slide 1 (context only) ---\nIntro text",
        "--- Slide 3 to explain (2 image(s)) ---\nRun",
        Path("a.png"),  # every step image, full size
        Path("b.png"),
    ]


def test_explain_slide_sets_the_real_slide_index():
    client = LLMClient(CostTracker(), SameAnswerProvider())
    assert explain_slide(client, SLIDES[1], DECK_MAP, BY_INDEX).slide_index == 2


def test_explain_all_explains_every_slide():
    tracker = CostTracker()
    explanations = explain_all(LLMClient(tracker, SameAnswerProvider()), SLIDES, DECK_MAP)
    assert sorted(explanations) == [1, 2, 3]
    assert len(tracker.records) == 3  # one call per slide, all recorded


def test_one_failing_slide_does_not_stop_the_others(caplog):
    client = LLMClient(CostTracker(), SameAnswerProvider(fail_on_slide=2))
    with caplog.at_level(logging.ERROR):
        explanations = explain_all(client, SLIDES, DECK_MAP)
    assert sorted(explanations) == [1, 3]
    assert "slide 2 failed" in caplog.text


def test_save_explanations_writes_both_files_in_slide_order(tmp_path):
    explanations = explain_all(LLMClient(CostTracker(), SameAnswerProvider()), SLIDES, DECK_MAP)
    shuffled = {i: explanations[i] for i in [3, 1, 2]}

    md_path = save_explanations(shuffled, tmp_path)

    data = json.loads((tmp_path / "explanations.json").read_text(encoding="utf-8"))
    assert [x["slide_index"] for x in data] == [1, 2, 3]
    assert md_path == tmp_path / "explanations.md"
    assert md_path.read_text(encoding="utf-8").startswith("# Explanations")


def route(slide_type: str, index: int = 1) -> RouteDecision:
    return RouteDecision(slide_index=index, slide_type=slide_type, confidence=0.9)


def test_explainer_kind_follows_the_router_label():
    plain = SLIDES[0]
    flagged = SLIDES[2].model_copy(update={"is_walkthrough": True})
    assert explainer_kind(plain, None) is None  # no label: the general explainer
    assert explainer_kind(plain, route("table")) == "text"
    assert explainer_kind(plain, route("code")) == "formula_code"
    assert explainer_kind(flagged, route("diagram")) == "walkthrough"
    assert explainer_kind(flagged, route("code")) == "formula_code"  # like slide 15


def test_title_slide_uses_title_settings_and_both_prompt_parts():
    provider = FakeProvider(ANSWER)

    explain_slide(LLMClient(CostTracker(), provider), SLIDES[0], DECK_MAP, BY_INDEX, route("title"))

    cfg, system, _ = provider.calls[0]
    assert cfg.effort == "low"  # explainer_title in config.AGENT_MODELS
    assert "teaching assistant" in system  # the base prompt
    assert "title, outline or divider slide" in system  # the title focus


def test_explain_all_records_each_call_under_its_explainer():
    tracker = CostTracker()
    routes = {1: route("title", 1), 2: route("formula", 2)}  # slide 3 has no label

    explain_all(LLMClient(tracker, SameAnswerProvider()), SLIDES, DECK_MAP, routes)

    agents = sorted(r.agent for r in tracker.records)
    assert agents == ["explainer", "explainer_formula_code", "explainer_title"]


def test_feedback_adds_a_rewrite_request_after_the_normal_input():
    provider = FakeProvider(ANSWER)
    previous = explain_all(LLMClient(CostTracker(), SameAnswerProvider()), SLIDES, DECK_MAP)[3]
    review = Review(slide_index=3, approved=False, issues=["says 5 steps; slide shows 4"])

    explain_slide(
        LLMClient(CostTracker(), provider), SLIDES[2], DECK_MAP, BY_INDEX, None, (previous, review)
    )

    _, _, content = provider.calls[0]
    assert content[:-1] == build_content(SLIDES[2], DECK_MAP, BY_INDEX)  # normal input first
    assert content[-1].startswith("--- A fact-checker rejected your previous explanation ---")
    assert "## Slide 3: T" in content[-1]  # the previous explanation
    assert "- says 5 steps; slide shows 4" in content[-1]


class StepNotesProvider:
    """Returns an explanation with the given step notes."""

    def __init__(self, notes: list[str]) -> None:
        self.notes = notes

    def generate(self, cfg, system, content) -> LLMResponse:
        answer = json.loads(ANSWER) | {"step_notes": self.notes}
        return LLMResponse(json.dumps(answer), "claude-opus-5-5", Usage(100, 50))


def test_one_step_note_per_image_is_kept():
    client = LLMClient(CostTracker(), StepNotesProvider(["first", "second"]))
    e = explain_slide(client, SLIDES[2], DECK_MAP, BY_INDEX)  # slide 3 has 2 step images
    assert e.step_notes == ["first", "second"]
    assert e.explanation == "E"


def test_wrong_number_of_step_notes_is_merged_into_the_explanation(caplog):
    client = LLMClient(CostTracker(), StepNotesProvider(["a", "b", "c"]))
    with caplog.at_level(logging.WARNING):
        e = explain_slide(client, SLIDES[2], DECK_MAP, BY_INDEX)
    assert e.step_notes == []
    assert e.explanation == "E\n\na\n\nb\n\nc"  # nothing is lost
    assert "slide 3 has 3 step notes for 2 images" in caplog.text


def test_step_notes_on_a_one_image_slide_are_merged():
    client = LLMClient(CostTracker(), StepNotesProvider(["only"]))
    e = explain_slide(client, SLIDES[0], DECK_MAP, BY_INDEX)
    assert (e.step_notes, e.explanation) == ([], "E\n\nonly")


def test_a_long_introduction_with_step_notes_gives_a_warning(caplog, monkeypatch):
    long_answer = json.loads(ANSWER) | {"explanation": "x" * 700, "step_notes": ["a", "b"]}
    monkeypatch.setattr(
        StepNotesProvider,
        "generate",
        lambda self, cfg, system, content: LLMResponse(
            json.dumps(long_answer), "claude-opus-5-5", Usage(100, 50)
        ),
    )
    client = LLMClient(CostTracker(), StepNotesProvider([]))
    with caplog.at_level(logging.WARNING):
        e = explain_slide(client, SLIDES[2], DECK_MAP, BY_INDEX)
    assert e.step_notes == ["a", "b"]  # kept: the warning only measures
    assert "slide 3 introduction is 700 chars" in caplog.text
