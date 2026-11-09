import pytest
from pydantic import ValidationError

from slide_explainer.schemas import BaselineResult, DeckMap, QuizQuestion, RouteDecision

BASELINE_JSON = """
{
  "explanations": [
    {
      "slide_index": 1,
      "title": "Informed search",
      "explanation": "Heuristics guide the search toward the goal.",
      "key_points": ["h(s) estimates the remaining cost"],
      "terms": {"heuristic": "an estimate of distance to the goal"}
    }
  ],
  "summary": "The deck introduces heuristics, then GBFS, A*, IDA* and beam search.",
  "quiz": [
    {
      "question": "Which algorithm orders the frontier by g(n) + h(n)?",
      "options": ["GBFS", "A*", "UCS", "Beam search"],
      "answer_index": 1,
      "source_slides": [20]
    }
  ]
}
"""


def test_baseline_result_from_model_json():
    result = BaselineResult.model_validate_json(BASELINE_JSON)
    assert result.explanations[0].terms["heuristic"].startswith("an estimate")
    assert result.quiz[0].options[result.quiz[0].answer_index] == "A*"


def test_quiz_question_requires_answer_index():
    with pytest.raises(ValidationError, match="answer_index"):
        QuizQuestion(question="?", options=["a", "b"], source_slides=[1])


DECK_MAP_JSON = """
{
  "deck_title": "Practice 2: Informed Search",
  "main_topic": "Heuristics and best-first search algorithms",
  "audience_level": "intermediate",
  "sections": [
    {"title": "Heuristics", "first_slide": 2, "last_slide": 9, "summary": "What a heuristic is."}
  ],
  "key_concepts": [{"name": "admissible heuristic", "defined_on_slide": 6}],
  "slide_roles": {"1": "intro", "6": "definition", "16": "example"},
  "depends_on": {"16": [15, 11]}
}
"""


def test_deck_map_from_model_json():
    deck_map = DeckMap.model_validate_json(DECK_MAP_JSON)
    assert deck_map.slide_roles[6] == "definition"  # JSON key "6" became the int 6
    assert deck_map.depends_on[16] == [15, 11]
    assert deck_map.sections[0].last_slide == 9


def test_deck_map_rejects_unknown_audience_level():
    bad = DECK_MAP_JSON.replace('"intermediate"', '"beginner"')
    with pytest.raises(ValidationError, match="audience_level"):
        DeckMap.model_validate_json(bad)


def test_route_decision_rejects_unknown_type():
    with pytest.raises(ValidationError, match="slide_type"):
        RouteDecision(slide_index=1, slide_type="chart", confidence=0.8)
