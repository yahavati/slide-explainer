"""Markdown export, shared by the baseline and the multi-agent pipeline."""

from slide_explainer.schemas import DeckMap, QuizQuestion, SlideExplanation, Transition


def explanation_lines(e: SlideExplanation) -> list[str]:
    lines = [f"## Slide {e.slide_index}: {e.title}", "", e.explanation, ""]
    lines += [f"Step {i} (image {i}): {note}" for i, note in enumerate(e.step_notes, 1)]
    lines += [""] if e.step_notes else []
    lines += [f"- {p}" for p in e.key_points] + [""]
    lines += [f"**{term}**: {meaning}  " for term, meaning in e.terms.items()] + [""]
    return lines


def explanations_markdown(explanations: list[SlideExplanation]) -> str:
    lines = ["# Explanations", ""]
    for e in explanations:
        lines += explanation_lines(e)
    return "\n".join(lines)


def letter(i: int) -> str:
    """0 -> A, 1 -> B, ..."""
    return chr(ord("A") + i)


def quiz_lines(quiz: list[QuizQuestion]) -> list[str]:
    lines = ["# Quiz", ""]
    for i, q in enumerate(quiz, start=1):
        lines.append(f"{i}. {q.question}")
        lines += [f"   {letter(j)}. {opt}" for j, opt in enumerate(q.options)]
        lines.append(f"   Answer: {letter(q.answer_index)} (slides {q.source_slides})")
        if q.explanation:
            lines.append(f"   {q.explanation}")
        lines.append("")
    return lines


def transition_lines(t: Transition) -> list[str]:
    """Each kind looks different: cards for intro/outro, a divider for a new section,
    a subtle line for continue, a linked line for return."""
    if t.kind == "deck_intro":
        return [f"> **About this lecture.** {t.text}", ""]
    if t.kind == "new_section":
        return ["---", "", f"# {t.opens_section}", "", f"> {t.text}", ""]
    if t.kind == "return":
        n = t.return_to_slide
        return [f"*↩ {t.text} ([slide {n}](#slide-{n}))*", ""]
    if t.kind == "deck_outro":
        return ["---", "", f"> **Wrap-up.** {t.text}", ""]
    return [f"*{t.text}*", ""]  # continue


def lecture_markdown(
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
    transitions: dict[int, Transition],
    n_slides: int,
) -> str:
    """The whole deck as one lecture: each slide's transition, then its explanation."""
    lines = [f"# {deck_map.deck_title}", ""]
    for i in range(1, n_slides + 2):  # n_slides + 1 holds the outro
        if i in transitions:
            lines += transition_lines(transitions[i])
        if i in explanations:
            lines += [f'<a id="slide-{i}"></a>', ""] + explanation_lines(explanations[i])
    return "\n".join(lines)


def practice_quiz_lines(quiz: list[QuizQuestion]) -> list[str]:
    """Questions and options only; the answers come later (answer_key_lines)."""
    lines = ["# Quiz", ""]
    for i, q in enumerate(quiz, start=1):
        lines.append(f"{i}. {q.question}")
        lines += [f"   {letter(j)}. {opt}" for j, opt in enumerate(q.options)]
        lines.append("")
    return lines


def answer_key_lines(quiz: list[QuizQuestion]) -> list[str]:
    lines = ["# Answers", ""]
    for i, q in enumerate(quiz, start=1):
        word = "slide" if len(q.source_slides) == 1 else "slides"
        slides = ", ".join(map(str, q.source_slides))
        lines.append(
            f"{i}. **{letter(q.answer_index)}** ({word} {slides}) {q.explanation}".rstrip()
        )
    return lines + [""]


def deck_markdown(
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
    transitions: dict[int, Transition],
    n_slides: int,
    summary: str,
    quiz: list[QuizQuestion],
) -> str:
    """The whole explained deck in one file: lecture, summary, quiz, then the answers.

    The answers come last, so the reader can try the quiz before seeing them.
    """
    lines = [lecture_markdown(deck_map, explanations, transitions, n_slides), ""]
    lines += ["---", "", "# Summary", "", summary.strip(), ""]
    if quiz:
        lines += ["---", ""] + practice_quiz_lines(quiz) + ["---", ""] + answer_key_lines(quiz)
    return "\n".join(lines)
