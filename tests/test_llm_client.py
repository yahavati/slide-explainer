import base64
import io
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import BaseModel

from slide_explainer.config import ModelConfig
from slide_explainer.llm.client import (
    AnthropicProvider,
    LLMClient,
    LLMInvalidJSON,
    LLMResponse,
    SmallImage,
    _to_block,
)
from slide_explainer.llm.cost import CostTracker, Usage


class FakeProvider:
    """Stands in for the real API: returns canned answers and remembers what it was sent."""

    def __init__(self, *answers: str, model: str = "claude-opus-5-5") -> None:
        self.answers = list(answers)
        self.model = model
        self.calls: list[tuple] = []

    def generate(self, cfg, system, content) -> LLMResponse:
        self.calls.append((cfg, system, content))
        return LLMResponse(self.answers.pop(0), self.model, Usage(1000, 500))


def test_complete_returns_text_and_records_cost():
    tracker = CostTracker()
    provider = FakeProvider("hello")
    client = LLMClient(tracker, provider)

    assert client.complete("baseline", "system prompt", ["hi"]) == "hello"

    cfg, system, content = provider.calls[0]
    assert cfg.model == "claude-opus-5-5"  # taken from config.AGENT_MODELS["baseline"]
    assert (system, content) == ("system prompt", ["hi"])
    (record,) = tracker.records
    assert record.agent == "baseline"
    assert record.cost_usd == pytest.approx(0.014)


def test_unpriced_fallback_model_is_costed_as_requested_model():
    tracker = CostTracker()
    client = LLMClient(tracker, FakeProvider("ok", model="claude-some-fallback"))

    client.complete("baseline", "s", ["hi"])

    assert tracker.records[0].model == "claude-some-fallback"  # real model is still recorded
    assert tracker.records[0].cost_usd == pytest.approx(0.014)  # priced as claude-opus-5-5


class Point(BaseModel):
    x: int
    y: int


def test_structured_retries_with_validation_error():
    tracker = CostTracker()
    provider = FakeProvider('{"x": 1}', '{"x": 1, "y": 2}')  # first answer is missing "y"
    client = LLMClient(tracker, provider)

    point = client.structured("baseline", "Give a point.", ["go"], Point)

    assert point == Point(x=1, y=2)
    assert len(tracker.records) == 2  # both attempts are paid for and recorded
    _, system, retry_content = provider.calls[1]
    assert '"y"' in system  # the JSON schema was added to the system prompt
    assert retry_content[0] == "go"  # original request is resent...
    assert "Field required" in retry_content[-1]  # ...plus Pydantic's error message


def test_structured_accepts_fenced_json():
    client = LLMClient(CostTracker(), FakeProvider('Sure!\n```json\n{"x": 3, "y": 4}\n```'))
    assert client.structured("baseline", "s", ["go"], Point) == Point(x=3, y=4)


def test_structured_gives_up_after_retries():
    tracker = CostTracker()
    client = LLMClient(tracker, FakeProvider("nope", "still nope", "{}"))

    with pytest.raises(LLMInvalidJSON):
        client.structured("baseline", "s", ["go"], Point)
    assert len(tracker.records) == 3  # 1 try + STRUCTURED_RETRIES (2)


def _decoded_size(block: dict) -> tuple[int, int]:
    raw = base64.standard_b64decode(block["source"]["data"])
    return Image.open(io.BytesIO(raw)).size


def test_image_block_shrinks_large_images(tmp_path):
    path = tmp_path / "big.png"
    Image.new("RGB", (3000, 1500), "white").save(path)
    assert _decoded_size(_to_block(path)) == (1568, 784)


def test_image_block_keeps_small_images(tmp_path):
    path = tmp_path / "beamer.png"
    Image.new("RGB", (945, 532), "white").save(path)
    assert _decoded_size(_to_block(path)) == (945, 532)


def test_small_image_is_sent_at_its_own_size(tmp_path):
    path = tmp_path / "big.png"
    Image.new("RGB", (3000, 1500), "white").save(path)
    assert _decoded_size(_to_block(SmallImage(path, 768))) == (768, 384)


def test_text_part_becomes_text_block():
    assert _to_block("hello") == {"type": "text", "text": "hello"}


class FakeStream:
    """Stands in for the SDK's stream: records the request, returns one canned message."""

    def __init__(self, sent: dict, **kwargs) -> None:
        sent.update(kwargs)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def get_final_message(self):
        block = lambda kind, text: SimpleNamespace(type=kind, text=text)  # noqa: E731
        usage = SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        )
        return SimpleNamespace(
            stop_reason="end_turn",
            model="claude-haiku-5-5",
            usage=usage,
            content=[block("thinking", "my draft"), block("text", "final answer")],
        )


@pytest.mark.parametrize("thinking", [True, False])
def test_provider_sends_thinking_only_when_on_and_returns_only_text(thinking):
    provider = AnthropicProvider.__new__(AnthropicProvider)  # skip __init__: no API key needed
    sent: dict = {}
    stream = lambda **kwargs: FakeStream(sent, **kwargs)  # noqa: E731
    provider._client = SimpleNamespace(
        beta=SimpleNamespace(messages=SimpleNamespace(stream=stream))
    )
    cfg = ModelConfig("claude-haiku-5-5", effort="low", max_tokens=100, thinking=thinking)

    resp = provider.generate(cfg, "system", ["hi"])

    assert resp.text == "final answer"  # the thinking block is not part of the answer
    assert ("thinking" in sent) == thinking
    if thinking:
        assert sent["thinking"] == {"type": "adaptive"}
