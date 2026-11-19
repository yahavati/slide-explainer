import json

from eval.metrics import COVERAGE_PROMPT, judge_slide, load_system, score
from slide_explainer.config import CHEAP_MODEL
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import BaselineResult, SlideExplanation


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
