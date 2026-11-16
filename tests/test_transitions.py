import logging

from slide_explainer.agents.transitions import (
    PROMPT,
    build_content,
    plan_transitions,
    write_all,
    write_transition,
)
from slide_explainer.config import CHEAP_MODEL
from slide_explainer.export import lecture_markdown
from slide_explainer.llm.client import LLMClient, LLMResponse
from slide_explainer.llm.cost import CostTracker, Usage
from slide_explainer.schemas import SlideExplanation, Transition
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


class TransitionProvider:
    """Fake LLM: returns padded text, fails before one slide if asked."""

    def __init__(self, fail_before: int | None = None) -> None:
        self.fail_before = fail_before
        self.cfgs = []

    def generate(self, cfg, system, content) -> LLMResponse:
        assert system == PROMPT
        self.cfgs.append(cfg)
        if self.fail_before is not None and f"Next slide {self.fail_before}:" in "\n".join(content):
            raise RuntimeError("simulated API failure")
        return LLMResponse("  A bridge.\n", "claude-haiku-5-5", Usage(50, 20))


class ScriptedProvider:
    """Fake LLM that returns the given answers in order and records each call's content."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.contents = []

    def generate(self, cfg, system, content) -> LLMResponse:
        self.contents.append(content)
        return LLMResponse(self.answers.pop(0), "claude-haiku-5-5", Usage(50, 20))


RETURN_6 = Transition(before_slide=6, kind="return", return_to_slide=2)  # limit: 30 words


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


def test_build_content_gives_each_kind_what_it_needs():
    explanations = explained(1, 2, 5, 6, 7)
    ret = build_content(
        Transition(before_slide=6, kind="return", return_to_slide=2), DECK, explanations
    )
    intro = build_content(Transition(before_slide=1, kind="deck_intro"), DECK, explanations)
    outro = build_content(Transition(before_slide=8, kind="deck_outro"), DECK, explanations)

    assert "Earlier slide 2: Title 2\n- point 2" in ret
    assert not any("Previous slide" in p for p in intro)
    assert not any("Next slide" in p for p in outro)
    assert any(p.startswith("Sections:") for p in intro)


def test_write_all_uses_the_cheap_model_and_fills_text():
    provider = TransitionProvider()

    transitions = write_all(LLMClient(CostTracker(), provider), DECK, explained(*range(1, 8)), 7)

    assert sorted(transitions) == list(range(1, 9))
    assert all(t.text == "A bridge." for t in transitions.values())
    assert all(cfg.model == CHEAP_MODEL for cfg in provider.cfgs)
    assert len(provider.cfgs) == 8  # a good answer is never retried


def test_build_content_states_position_and_length():
    content = build_content(RETURN_6, DECK, explained(*range(1, 8)))

    assert "Position: the reader has just finished slide 5" in content[0]
    assert "at most 30 words" in content[0]


def test_too_long_answer_is_retried_once_with_the_reason():
    provider = ScriptedProvider("word " * 60, "Back to slide 2 for a moment.")
    client = LLMClient(CostTracker(), provider)

    t = write_transition(client, RETURN_6, DECK, explained(*range(1, 8)))

    assert t.text == "Back to slide 2 for a moment."
    assert len(provider.contents) == 2
    assert "rejected: too long (60 words)" in provider.contents[1][-1]


def test_still_broken_after_retry_keeps_the_last_paragraph(caplog):
    leak = "Too long draft.\n\nWait, that is too long. Corrected:\n\nBack to slide 2."
    client = LLMClient(CostTracker(), ScriptedProvider(leak, leak))

    with caplog.at_level(logging.WARNING):
        t = write_transition(client, RETURN_6, DECK, explained(*range(1, 8)))

    assert t.text == "Back to slide 2."  # drafts end with the corrected version
    assert "before slide 6 still more than one paragraph" in caplog.text


def test_still_too_long_after_retry_is_kept_whole():
    long = "word " * 60
    client = LLMClient(CostTracker(), ScriptedProvider(long, long))

    t = write_transition(client, RETURN_6, DECK, explained(*range(1, 8)))

    assert t.text == long.strip()  # a long bridge beats a missing one


def test_failed_transition_is_skipped_and_logged(caplog):
    client = LLMClient(CostTracker(), TransitionProvider(fail_before=4))

    with caplog.at_level(logging.ERROR):
        transitions = write_all(client, DECK, explained(*range(1, 8)), 7)

    assert 4 not in transitions and len(transitions) == 7
    assert "before slide 4 failed" in caplog.text


def test_lecture_markdown_formats_each_kind():
    plan = {
        t.before_slide: t.model_copy(update={"text": "Bridge."}) for t in plan_transitions(DECK, 7)
    }

    md = lecture_markdown(DECK, explained(*range(1, 8)), plan, 7)

    assert md.index("**About this lecture.**") < md.index("## Slide 1:")
    assert "---\n\n# S3\n\n> Bridge." in md  # a section divider, bigger than a slide heading
    assert "([slide 2](#slide-2))" in md and '<a id="slide-2"></a>' in md
    assert md.rstrip().endswith("> **Wrap-up.** Bridge.")
