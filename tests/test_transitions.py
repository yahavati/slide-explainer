import json
import logging
import re

from slide_explainer.agents.transitions import (
    PROMPT,
    build_content,
    group_by_section,
    plan_transitions,
    write_all,
    write_group,
)
from slide_explainer.config import CHEAP_MODEL
from slide_explainer.export import lecture_markdown
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import SlideExplanation
from tests.test_mapper import make_map

# Sections S1 = 1-2, S3 = 3-4, S5 = 5-7. Slide 4 relies on the ADJACENT section only;
# slides 6 and 7 rely on S1, two sections back.
DECK = make_map([(1, 2), (3, 4), (5, 7)], depends_on={4: [1], 6: [1, 2], 7: [2]})


def explained(*indexes: int) -> dict[int, SlideExplanation]:
    return {
        i: SlideExplanation(
            slide_index=i, title=f"Title {i}", explanation="E", key_points=[f"point {i}"], terms={}
        )
        for i in indexes
    }


EXPLAINED = explained(*range(1, 8))
GROUPS = group_by_section(plan_transitions(DECK, 7), DECK)
S5 = GROUPS[3]  # new_section before 5, return before 6, continue before 7


def requested(content) -> list[int]:
    """The before_slide numbers a call asks for (from its to-do list, the last part)."""
    return [int(n) for n in re.findall(r"- before slide (\d+) \|", content[-1])]


def answer(texts: dict[int, str]) -> str:
    items = [{"before_slide": i, "text": t} for i, t in texts.items()]
    return json.dumps({"transitions": items})


class TransitionProvider:
    """Fake LLM: answers every requested transition with padded text; can fail one group."""

    def __init__(self, fail_before: int | None = None) -> None:
        self.fail_before = fail_before
        self.cfgs = []

    def generate(self, cfg, system, content) -> LLMResponse:
        assert system.startswith(PROMPT)  # structured() appends the JSON schema
        self.cfgs.append(cfg)
        wanted = requested(content)
        if self.fail_before in wanted:
            raise RuntimeError("simulated API failure")
        return LLMResponse(answer({i: "  A bridge. " for i in wanted}), CHEAP_MODEL, Usage(50, 20))


class ScriptedProvider:
    """Fake LLM that returns the given answers in order and records each call's content."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.contents = []

    def generate(self, cfg, system, content) -> LLMResponse:
        self.contents.append(content)
        return LLMResponse(self.answers.pop(0), CHEAP_MODEL, Usage(50, 20))


def test_plan_decides_every_kind():
    plan = plan_transitions(DECK, 7)

    assert [(t.before_slide, t.kind) for t in plan] == [
        (1, "deck_intro"),
        (2, "continue"),
        (3, "new_section"),
        (4, "continue"),  # relies on slide 1, but S1 is the adjacent section
        (5, "new_section"),
        (6, "return"),
        (7, "continue"),  # one return per section
        (8, "deck_outro"),
    ]
    assert (plan[2].closes_section, plan[2].opens_section) == ("S1", "S3")
    assert plan[5].return_to_slide == 2  # the most recent of the far slides


def test_new_section_wins_over_return():
    deck = make_map([(1, 2), (3, 4), (5, 6)], depends_on={5: [1]})

    assert plan_transitions(deck, 6)[4].kind == "new_section"  # before slide 5


def test_groups_are_intro_each_section_outro():
    assert [[t.before_slide for t in g] for g in GROUPS] == [[1], [2], [3, 4], [5, 6, 7], [8]]


def test_build_content_has_notes_and_a_todo_list():
    content = build_content(S5, DECK, EXPLAINED)

    # notes on the slide before the section, the section's slides, and the returned-to slide
    assert re.findall(r"Slide (\d+):", content[-2]) == ["2", "4", "5", "6", "7"]
    assert requested(content) == [5, 6, 7]
    assert "kind: return | at most 30 words" in content[-1]
    assert "recalls: slide 2" in content[-1]
    assert "position: the reader has just finished slide 5" in content[-1]
    assert "closes: S3" in content[-1] and "opens: S5" in content[-1]


def test_intro_gets_the_sections_and_no_previous_slide():
    content = build_content(GROUPS[0], DECK, EXPLAINED)

    assert any(p.startswith("Sections:") for p in content)
    assert re.findall(r"Slide (\d+):", content[-2]) == ["1"]


def test_write_all_one_call_per_group_with_the_cheap_model():
    provider = TransitionProvider()

    transitions = write_all(LLMClient(CostTracker(), provider), DECK, EXPLAINED, 7)

    assert sorted(transitions) == list(range(1, 9))
    assert all(t.text == "A bridge." for t in transitions.values())
    assert len(provider.cfgs) == 5  # intro + 3 sections + outro, no retries
    assert all(cfg.model == CHEAP_MODEL for cfg in provider.cfgs)


def test_failed_group_is_skipped_and_logged(caplog):
    client = LLMClient(CostTracker(), TransitionProvider(fail_before=4))

    with caplog.at_level(logging.ERROR):
        transitions = write_all(client, DECK, EXPLAINED, 7)

    assert sorted(transitions) == [1, 2, 5, 6, 7, 8]  # the S3 group (3, 4) is missing
    assert "group before slides [3, 4] failed" in caplog.text


def test_broken_items_are_retried_once_and_only_they_change():
    first = answer({5: "Fine.", 6: "word " * 60})  # 6 too long, 7 missing
    second = answer({5: "Changed.", 6: "Back to slide 2.", 7: "On we go."})
    provider = ScriptedProvider(first, second)

    written = write_group(LLMClient(CostTracker(), provider), S5, DECK, EXPLAINED)

    assert [t.text for t in written] == ["Fine.", "Back to slide 2.", "On we go."]
    assert len(provider.contents) == 2
    assert "before slide 6: too long (60 words)" in provider.contents[1][-1]
    assert "before slide 7: missing" in provider.contents[1][-1]


def test_still_broken_after_retry_keeps_last_paragraph_or_drops(caplog):
    leak = "Draft.\n\nWait, too long. Corrected:\n\nBack to slide 2."
    bad = answer({5: "Fine.", 6: leak})  # 7 missing both times
    client = LLMClient(CostTracker(), ScriptedProvider(bad, bad))

    with caplog.at_level(logging.WARNING):
        written = write_group(client, S5, DECK, EXPLAINED)

    assert {t.before_slide: t.text for t in written} == {5: "Fine.", 6: "Back to slide 2."}
    assert "before slide 6 still more than one paragraph" in caplog.text
    assert "before slide 7 still missing" in caplog.text


def test_lecture_markdown_formats_each_kind():
    plan = {
        t.before_slide: t.model_copy(update={"text": "Bridge."}) for t in plan_transitions(DECK, 7)
    }

    md = lecture_markdown(DECK, EXPLAINED, plan, 7)

    assert md.index("**About this lecture.**") < md.index("## Slide 1:")
    assert "---\n\n# S3\n\n> Bridge." in md  # a section divider, bigger than a slide heading
    assert "([slide 2](#slide-2))" in md and '<a id="slide-2"></a>' in md
    assert md.rstrip().endswith("> **Wrap-up.** Bridge.")
