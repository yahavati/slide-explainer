from pydantic import BaseModel

from slide_explainer.language import LANGUAGES, language_rule
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage


class FakeProvider:
    """Returns the same answer every time and remembers each system prompt it was sent."""

    def __init__(self, answer: str = "ok") -> None:
        self.answer = answer
        self.systems: list[str] = []

    def generate(self, cfg, system, content) -> LLMResponse:
        self.systems.append(system)
        return LLMResponse(self.answer, "claude-opus-5-5", Usage(10, 5))


def test_the_rule_per_language():
    assert LANGUAGES == ("auto", "he", "en")
    assert language_rule("auto") == ""
    assert "Hebrew" in language_rule("he")
    assert "English" in language_rule("en")


def test_writing_agents_get_the_rule_router_and_critic_do_not():
    provider = FakeProvider()
    client = LLMClient(CostTracker(), provider, language="he")

    for agent in ("explainer_text", "router", "critic"):
        client.complete(agent, "system prompt", ["slide"])

    explainer, router, critic = provider.systems
    assert explainer == f"system prompt\n\n{language_rule('he')}"
    assert router == critic == "system prompt"


def test_auto_leaves_every_prompt_unchanged():
    provider = FakeProvider()
    client = LLMClient(CostTracker(), provider)  # language defaults to auto

    for agent in ("mapper", "explainer_text", "summarizer", "quiz", "transition"):
        client.complete(agent, "system prompt", ["slide"])

    assert provider.systems == ["system prompt"] * 5


class Title(BaseModel):
    title: str


def test_structured_calls_get_the_rule_after_the_schema():
    provider = FakeProvider('{"title": "חיפוש"}')
    client = LLMClient(CostTracker(), provider, language="he")

    assert client.structured("mapper", "map the deck", ["slides"], Title).title == "חיפוש"

    (system,) = provider.systems
    assert system.startswith("map the deck")
    assert "JSON Schema" in system
    assert system.endswith(language_rule("he"))
