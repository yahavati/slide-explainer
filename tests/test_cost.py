import json

import pytest

from slide_explainer.llm.cost import CallRecord, CostTracker, Usage, cost_usd


def test_cost_opus_by_hand():
    # (1000 * $4 + 500 * $20) / 1M
    assert cost_usd("claude-opus-5-5", Usage(1000, 500)) == pytest.approx(0.014)


def test_cost_includes_cache_tokens():
    # cache write = 1.25 * $4 = $5/M, cache read = $0.20/M
    usage = Usage(input_tokens=0, output_tokens=0, cache_write_tokens=1000, cache_read_tokens=1000)
    assert cost_usd("claude-opus-5-5", usage) == pytest.approx((1000 * 5 + 1000 * 0.20) / 1e6)


def test_haiku_long_prompt_price():
    short = cost_usd("claude-haiku-5-5", Usage(100_000, 0))
    long = cost_usd("claude-haiku-5-5", Usage(100_001, 0))
    assert short == pytest.approx(100_000 * 0.10 / 1e6)
    assert long == pytest.approx(100_001 * 0.50 / 1e6)


def test_unknown_model_raises():
    with pytest.raises(KeyError, match="No price"):
        cost_usd("some-new-model", Usage(1, 1))


def test_tracker_totals_and_save(tmp_path):
    tracker = CostTracker()
    tracker.add(CallRecord("explainer", "claude-opus-5-5", Usage(1000, 500), 0.014, 2.0))
    tracker.add(CallRecord("explainer", "claude-opus-5-5", Usage(1000, 500), 0.014, 3.0))
    tracker.add(CallRecord("router", "claude-haiku-5-5", Usage(200, 10), 0.000025, 0.5))

    assert tracker.total_usd == pytest.approx(0.028025)
    assert tracker.by_agent()["explainer"]["calls"] == 2
    assert tracker.by_agent()["explainer"]["input_tokens"] == 2000

    path = tmp_path / "cost.json"
    tracker.save(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["calls"]) == 3
    assert data["calls"][0]["usage"]["output_tokens"] == 500
