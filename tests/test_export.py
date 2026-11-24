from slide_explainer.export import explanation_lines, explanations_markdown
from slide_explainer.schemas import SlideExplanation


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
