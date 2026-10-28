"""Markdown export, shared by the baseline and the multi-agent pipeline."""

from slide_explainer.schemas import SlideExplanation


def explanation_lines(e: SlideExplanation) -> list[str]:
    lines = [f"## Slide {e.slide_index}: {e.title}", "", e.explanation, ""]
    lines += [f"- {p}" for p in e.key_points] + [""]
    lines += [f"**{term}**: {meaning}  " for term, meaning in e.terms.items()] + [""]
    return lines


def explanations_markdown(explanations: list[SlideExplanation]) -> str:
    lines = ["# Explanations", ""]
    for e in explanations:
        lines += explanation_lines(e)
    return "\n".join(lines)
