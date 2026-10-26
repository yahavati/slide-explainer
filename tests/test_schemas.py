import pytest
from pydantic import ValidationError

from slide_explainer.schemas import BaselineResult, QuizQuestion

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
