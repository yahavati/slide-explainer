from slide_explainer.export import explanations_markdown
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
