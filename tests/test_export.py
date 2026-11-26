from slide_explainer.export import deck_markdown, explanation_lines, explanations_markdown
from slide_explainer.schemas import DeckMap, QuizQuestion, SlideExplanation


def test_explanations_markdown_format():
    e = SlideExplanation(
        slide_index=6,
        title="Heuristic properties",
        explanation="Admissible means never overestimating.",
        key_points=["h(s) <= h*(s)"],
        terms={"admissible": "never overestimates the true cost"},
    )
    md = explanations_markdown([e])
    assert md.startswith("# Explanations")
    assert "## Slide 6: Heuristic properties" in md
    assert "- h(s) <= h*(s)" in md
    assert "**admissible**: never overestimates the true cost" in md


def test_step_notes_follow_the_explanation_with_their_image_numbers():
    e = SlideExplanation(
        slide_index=27,
        title="RPG",
        explanation="Overview.",
        key_points=[],
        terms={},
        step_notes=["Start with F0.", "Add A0."],
    )
    lines = explanation_lines(e)
    at = lines.index("Overview.")
    assert lines[at + 2 : at + 4] == [
        "Step 1 (image 1): Start with F0.",
        "Step 2 (image 2): Add A0.",
    ]


def deck_parts():
    deck_map = DeckMap(
        deck_title="Informed Search",
        main_topic="search",
        audience_level="intro",
        sections=[],
        key_concepts=[],
        slide_roles={},
        depends_on={},
    )
    e = SlideExplanation(
        slide_index=1, title="A*", explanation="f = g + h.", key_points=[], terms={}
    )
    q = QuizQuestion(
        question="What does A* add to UCS?",
        options=["a heuristic", "a stack", "nothing", "randomness"],
        answer_index=0,
        source_slides=[1, 2],
        explanation="It adds h.",
    )
    return deck_map, {1: e}, q


def test_deck_markdown_order_with_answers_last():
    deck_map, explanations, q = deck_parts()

    md = deck_markdown(deck_map, explanations, {}, 1, "The summary.", [q])

    order = [
        "# Informed Search",
        "## Slide 1: A*",
        "# Summary",
        "The summary.",
        "# Quiz",
        "# Answers",
    ]
    positions = [md.index(part) for part in order]
    assert positions == sorted(positions)
    assert "1. **A** (slides 1, 2) It adds h." in md
    assert "Answer" not in md[: md.index("# Answers")]  # the quiz part gives nothing away


def test_deck_markdown_without_a_quiz():
    deck_map, explanations, _ = deck_parts()

    md = deck_markdown(deck_map, explanations, {}, 1, "The summary.", [])

    assert "# Summary" in md and "# Quiz" not in md and "# Answers" not in md
