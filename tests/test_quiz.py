import json
import logging

from slide_explainer.agents.quiz import (
    build_content,
    place_answer,
    problem,
    question_counts,
    write_quiz,
)
from slide_explainer.config import STRONG_MODEL
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import QuizQuestion, SlideExplanation
from tests.test_mapper import make_map

# S1 = 1-2 (agenda: no teaching slides), S3 = 3-5 (3 definitions),
# S6 = 6-13 (6 examples, then 2 "other" slides).
ROLES = {1: "intro", 2: "other", 3: "definition", 4: "definition", 5: "definition"}
ROLES |= {i: "example" for i in range(6, 12)} | {12: "other", 13: "other"}
DECK = make_map([(1, 2), (3, 5), (6, 13)], roles=ROLES)
EXPLAINED = {
    i: SlideExplanation(slide_index=i, title=f"T{i}", explanation=f"E{i}", key_points=[], terms={})
    for i in range(1, 14)
}


def q(text: str, slides: list[int], answer: int = 0, options=None) -> dict:
    return {
        "question": text,
        "options": options or ["a", "b", "c", "d"],
        "answer_index": answer,
        "source_slides": slides,
        "explanation": "Because.",
    }


def answer(*questions: dict) -> str:
    return json.dumps({"questions": list(questions)})


class ScriptedProvider:
    """Fake LLM that returns the given answers in order and records each call."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.contents = []
        self.cfgs = []

    def generate(self, cfg, system, content) -> LLMResponse:
        self.cfgs.append(cfg)
        self.contents.append(content)
        return LLMResponse(self.answers.pop(0), STRONG_MODEL, Usage(100, 50))


def test_question_counts_follow_content_slides():
    # 0 teaching slides -> 0, 3 -> 1, 6 -> 2 (the "other" slides do not count)
    assert question_counts(DECK) == {0: 0, 1: 1, 2: 2}


def test_build_content_has_summary_and_todo_last():
    content = build_content(DECK, EXPLAINED, "The summary.", question_counts(DECK))

    assert "Deck summary:\nThe summary." in content[-2]
    assert content[-1].startswith("Questions to write, per section:")
    assert "- S3 (slides 3-5): 1 question(s)" in content[-1]
    assert "- S6 (slides 6-13): 2 question(s)" in content[-1]
    assert "S1 (" not in content[-1]  # no teaching slides (agenda): no question


def test_place_answer_moves_only_the_correct_option():
    question = QuizQuestion(
        question="Q", options=["x", "y", "z", "w"], answer_index=1, source_slides=[2]
    )

    moved = place_answer(question, 3)

    assert moved.options == ["x", "z", "w", "y"]
    assert moved.answer_index == 3


def test_problem_catches_broken_questions():
    def check(**changes):
        return problem(QuizQuestion.model_validate({**q("Q", [2]), **changes}), EXPLAINED)

    assert check() is None
    assert check(options=["a", "b", "c"]) == "needs exactly 4 options (got 3)"
    assert check(options=["a", "b", "A ", "d"]) == "two options are the same"
    long_correct = ["the one long correct answer", "b", "c", "d"]
    assert "much longer than the others" in check(options=long_correct)
    assert check(options=["a b c", "d e", "f g", "h i"]) is None  # 3 vs 2 words: exactly 1.5x
    assert check(answer_index=4) == "answer_index 4 is out of range"
    assert check(source_slides=[]) == "no source slides"
    assert check(source_slides=[3, 40]) == "cites slides without an explanation: [40]"


def test_retry_asks_only_for_missing_questions():
    first = answer(
        q("About S3", [3], answer=2),
        q("Extra S3", [4]),  # S3 is already full: dropped
        q("About S6", [2, 7], answer=1),  # belongs to S6, the section of its last slide
        q("Broken", [8], options=["a", "b", "c"]),
    )
    second = answer(q("Another S6", [9], answer=3), q("Late S3", [5]))
    provider = ScriptedProvider(first, second)

    quiz = write_quiz(LLMClient(CostTracker(), provider), DECK, EXPLAINED, "Summary.")

    assert [x.question for x in quiz] == ["About S3", "About S6", "Another S6"]
    assert [x.answer_index for x in quiz] == [0, 1, 2]  # A, B, C
    # the correct option moved with the index: c, b and d were the model's answers
    assert [x.options[x.answer_index] for x in quiz] == ["c", "b", "d"]
    retry = provider.contents[1][-1]
    assert "needs exactly 4 options (got 3)" in retry
    assert "- S6 (slides 6-13): 1 question(s)" in retry and "S3 (slides" not in retry
    assert "- About S3" in retry and "- About S6" in retry  # do not repeat these
    assert all(cfg.model == STRONG_MODEL for cfg in provider.cfgs)


def test_still_missing_after_retry_logs_and_returns_fewer(caplog):
    only_s3 = answer(q("About S3", [3]))
    client = LLMClient(CostTracker(), ScriptedProvider(only_s3, answer()))

    with caplog.at_level(logging.WARNING):
        quiz = write_quiz(client, DECK, EXPLAINED, "Summary.")

    assert [x.question for x in quiz] == ["About S3"]
    assert "section 'S6' has 0/2 questions after a retry" in caplog.text


def test_no_teaching_slides_means_no_call():
    title_only = make_map([(1, 2)], roles={1: "intro", 2: "other"})
    provider = ScriptedProvider()  # no answers: a call would fail

    assert write_quiz(LLMClient(CostTracker(), provider), title_only, EXPLAINED, "S.") == []
    assert provider.contents == []
