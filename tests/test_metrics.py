import json
from pathlib import Path

from eval.metrics import (
    COVERAGE_PROMPT,
    FAITHFULNESS_PROMPT,
    JUDGE_MODEL,
    Problem,
    faithfulness,
    faithfulness_scores,
    judge_slide,
    load_system,
    mentioned_content,
    mentioned_slides,
    score,
    words,
)
from slide_explainer.config import CHEAP_MODEL
from slide_explainer.llm.client import LLMClient, LLMResponse, SmallImage
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import BaselineResult, DeckMap, Section, Slide, SlideExplanation


def expl(i: int, text: str = "E") -> SlideExplanation:
    return SlideExplanation(slide_index=i, title=f"T{i}", explanation=text, key_points=[], terms={})


class JudgeProvider:
    """Fake judge: returns the given verdicts and records each call."""

    def __init__(self, verdicts: list[dict]) -> None:
        self.verdicts = verdicts
        self.calls = []

    def generate(self, cfg, system, content) -> LLMResponse:
        assert system.startswith(COVERAGE_PROMPT)
        self.calls.append((cfg, content))
        return LLMResponse(json.dumps({"verdicts": self.verdicts}), CHEAP_MODEL, Usage(50, 10))


def test_judge_slide_orders_verdicts_and_skipped_points_are_not_covered():
    provider = JudgeProvider([{"point": 3, "covered": True}, {"point": 1, "covered": True}])

    verdicts = judge_slide(LLMClient(CostTracker(), provider), ["a", "b", "c"], expl(1, "Text."))

    assert verdicts == [True, False, True]  # point 2 was not judged: not covered
    cfg, content = provider.calls[0]
    assert cfg.model == CHEAP_MODEL
    assert "Text." in content[0] and "2. b" in content[1]


def test_missing_explanation_covers_nothing_without_a_call():
    provider = JudgeProvider([])

    assert judge_slide(LLMClient(CostTracker(), provider), ["a", "b"], None) == [False, False]
    assert provider.calls == []


def test_score_counts_points_not_slides():
    assert score({1: [True], 2: [True, False, False]}) == 0.5  # 2 of 4 points


def test_load_system_reads_each_file_or_none(tmp_path):
    baseline = BaselineResult(explanations=[expl(1), expl(2)], summary="S", quiz=[])
    (tmp_path / "baseline.json").write_text(baseline.model_dump_json(), encoding="utf-8")
    full = [expl(1, "Full.").model_dump()]
    (tmp_path / "explanations.json").write_text(json.dumps(full), encoding="utf-8")

    assert sorted(load_system(tmp_path, "baseline")) == [1, 2]
    assert load_system(tmp_path, "full")[1].explanation == "Full."
    assert load_system(tmp_path, "no_critic") is None  # first-pass file missing: not run


# --- Faithfulness ---


class FaithProvider:
    """Fake judge: returns the given problems and records each call."""

    def __init__(self, problems: list[dict]) -> None:
        self.problems = problems
        self.calls = []

    def generate(self, cfg, system, content) -> LLMResponse:
        assert system.startswith(FAITHFULNESS_PROMPT)
        self.calls.append((cfg, content))
        return LLMResponse(json.dumps({"problems": self.problems}), JUDGE_MODEL, Usage(50, 10))


DECK = DeckMap(
    deck_title="D",
    main_topic="M",
    audience_level="intro",
    sections=[Section(title="S", first_slide=1, last_slide=2, summary="")],
    key_concepts=[],
    slide_roles={1: "definition", 2: "example"},
    depends_on={},
)


def test_judge_sees_the_slide_image_and_the_explanation():
    slide = Slide(index=1, image_path="p1.png", raw_text="hadd = 13", step_image_paths=["p1.png"])
    wrong = {"claim": "hadd = 12", "kind": "contradiction", "slide_shows": "hadd = 13"}
    provider = FaithProvider([wrong])

    problems = faithfulness(
        LLMClient(CostTracker(), provider), [slide], DECK, {1: expl(1, "So hadd = 12.")}
    )

    assert problems[1][0].kind == "contradiction"
    cfg, content = provider.calls[0]
    assert cfg.model == JUDGE_MODEL
    assert Path("p1.png") in content  # the image, sent like the explainer's
    assert any("So hadd = 12." in str(part) for part in content)


def test_slides_without_an_explanation_are_not_judged():
    slides = [Slide(index=i, image_path=f"p{i}.png", raw_text="t") for i in (1, 2)]
    provider = FaithProvider([])

    problems = faithfulness(LLMClient(CostTracker(), provider), slides, DECK, {2: expl(2)})

    assert problems == {2: []} and len(provider.calls) == 1


def test_faithfulness_scores_count_errors_apart_from_additions():
    def problem(kind: str) -> Problem:
        return Problem(claim="x", kind=kind, slide_shows="not on the slide")

    explanations = {i: expl(i, " ".join(["w"] * 50)) for i in (1, 2, 3)}
    n = sum(words(e) for e in explanations.values())  # includes the titles
    problems = {
        1: [problem("contradiction"), problem("added")],
        2: [problem("added")],  # only correct background: still error-free
        3: [problem("wrong")],
    }

    s = faithfulness_scores(problems, explanations)

    assert s["error_free_slides"] == 1 / 3
    assert s["errors_per_100_words"] == 100 * 2 / n
    assert s["added_per_100_words"] == 100 * 2 / n
    assert (s["contradictions"], s["wrong"], s["added"], s["words"]) == (1, 1, 2, n)


def test_claims_the_judge_cleared_are_dropped():
    slide = Slide(index=1, image_path="p1.png", raw_text="hmax = 4")
    cleared = {"claim": "hmax = 4", "slide_shows": "hmax = 4", "kind": "fine"}
    added = {"claim": "h is a guess", "slide_shows": "not on the slide", "kind": "added"}
    provider = FaithProvider([cleared, added])

    problems = faithfulness(LLMClient(CostTracker(), provider), [slide], DECK, {1: expl(1)})

    assert [p.kind for p in problems[1]] == ["added"]


def test_mentioned_slides_reads_english_and_hebrew():
    e = expl(2, "As on slide 3 and slides 5, 6. ראו שקף 9 ושקפים 10 ו-11.")
    # 2 is the header line's own number; mentioned_content always excludes the slide itself
    assert mentioned_slides(e) - {2} == {3, 5, 6, 9, 10, 11}


def test_judge_gets_mentioned_slides_it_would_not_otherwise_see():
    slides = {i: Slide(index=i, image_path=f"p{i}.png", raw_text=f"text {i}") for i in (2, 3, 5)}
    deck = DECK.model_copy(update={"depends_on": {2: [3]}})
    e = expl(2, "As on slide 3 and slides 5, 6.")

    parts = mentioned_content(slides[2], e, deck, slides)

    # 3 is a depends_on slide (already shown), 6 does not exist: only 5 is added
    assert parts == [
        "--- Slide 5 (mentioned by the explanation) ---\ntext 5",
        SmallImage(Path("p5.png"), 768),
    ]
