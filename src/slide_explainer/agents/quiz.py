"""Quiz: code decides how many questions each section gets and where the correct answer
goes; the model writes the questions."""

import argparse
import json
import logging
from collections import Counter
from pathlib import Path

from slide_explainer.agents import summarizer
from slide_explainer.agents.transitions import section_number
from slide_explainer.config import OUTPUT_DIR
from slide_explainer.export import quiz_lines
from slide_explainer.llm.client import Content, LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckMap, Quiz, QuizQuestion, SlideExplanation

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).parent.parent / "prompts" / "quiz.md").read_text(encoding="utf-8")
CONTENT_ROLES = {"definition", "example", "deep_dive"}
SLIDES_PER_QUESTION = 3  # per content slide
N_OPTIONS = 4
LENGTH_RATIO = 1.5  # correct option vs. the others' average length, in words


def question_counts(deck_map: DeckMap) -> dict[int, int]:
    """Section number -> how many questions: about one per 3 content slides (definition,
    example, deep dive), at least one; none for a section without them (agenda, closing)."""
    counts = {}
    for k, s in enumerate(deck_map.sections):
        slides = range(s.first_slide, s.last_slide + 1)
        content = sum(deck_map.slide_roles.get(i) in CONTENT_ROLES for i in slides)
        counts[k] = max(1, round(content / SLIDES_PER_QUESTION)) if content else 0
    return counts


def wanted_lines(deck_map: DeckMap, counts: dict[int, int]) -> str:
    """The to-do list: '- Heuristics (slides 5-12): 2 question(s)', skipping zeros."""
    return "\n".join(
        f"- {s.title} (slides {s.first_slide}-{s.last_slide}): {counts[k]} question(s)"
        for k, s in enumerate(deck_map.sections)
        if counts.get(k)
    )


def build_content(
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
    summary: str,
    counts: dict[int, int],
) -> Content:
    """The summarizer's input, then the summary, then the to-do list (last, like transitions)."""
    return summarizer.build_content(deck_map, explanations) + [
        f"Deck summary:\n{summary}",
        f"Questions to write, per section:\n{wanted_lines(deck_map, counts)}",
    ]


def problem(q: QuizQuestion, explanations: dict[int, SlideExplanation]) -> str | None:
    """Why a question breaks the rules, or None if it is fine."""
    if len(q.options) != N_OPTIONS:
        return f"needs exactly {N_OPTIONS} options (got {len(q.options)})"
    if len({o.strip().lower() for o in q.options}) < N_OPTIONS:
        return "two options are the same"
    if not 0 <= q.answer_index < N_OPTIONS:
        return f"answer_index {q.answer_index} is out of range"
    others = [len(o.split()) for i, o in enumerate(q.options) if i != q.answer_index]
    if len(q.options[q.answer_index].split()) > LENGTH_RATIO * sum(others) / len(others):
        return "the correct option is much longer than the others, so it can be guessed"
    if not q.source_slides:
        return "no source slides"
    if unknown := [i for i in q.source_slides if i not in explanations]:
        return f"cites slides without an explanation: {unknown}"
    return None


def accept(
    questions: list[QuizQuestion],
    wanted: dict[int, int],
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
) -> tuple[dict[int, list[QuizQuestion]], list[str]]:
    """Keep valid questions, up to what each section needs. Also return why the others
    were rejected (the retry tells the model)."""
    kept: dict[int, list[QuizQuestion]] = {k: [] for k in wanted}
    rejected = []
    for q in questions:
        if issue := problem(q, explanations):
            rejected.append(f'"{q.question[:80]}": {issue}')
            continue
        k = section_number(deck_map, max(q.source_slides))
        if len(kept.get(k, [])) < wanted.get(k, 0):
            kept[k].append(q)
        # else: an extra question for a full section: dropped, the counts are fixed
    return kept, rejected


def ask(client: LLMClient, content: Content) -> list[QuizQuestion]:
    return client.structured("quiz", PROMPT, content, Quiz).questions


def place_answer(q: QuizQuestion, position: int) -> QuizQuestion:
    """Move the correct option to `position`; the other options keep their order."""
    options = list(q.options)
    correct = options.pop(q.answer_index)
    options.insert(position, correct)
    return q.model_copy(update={"options": options, "answer_index": position})


def write_quiz(
    client: LLMClient,
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
    summary: str,
) -> list[QuizQuestion]:
    """One call for the whole deck; one retry for missing or broken questions;
    then correct answers spread evenly over A-D."""
    counts = question_counts(deck_map)
    if not any(counts.values()):  # no teaching slides (e.g. a title-only deck): no call
        return []
    content = build_content(deck_map, explanations, summary, counts)
    kept, rejected = accept(ask(client, content), counts, deck_map, explanations)

    missing = {k: n - len(kept[k]) for k, n in counts.items() if len(kept[k]) < n}
    if missing:
        accepted = "\n".join(f"- {q.question}" for qs in kept.values() for q in qs)
        reasons = "\n".join(f"- {r}" for r in rejected) or "- some sections got too few"
        retry = content + [
            f"Your previous answer had problems:\n{reasons}\n"
            f"Write ONLY the missing questions:\n{wanted_lines(deck_map, missing)}\n"
            f"Do not repeat these accepted questions:\n{accepted}"
        ]
        more, _ = accept(ask(client, retry), missing, deck_map, explanations)
        for k, qs in more.items():
            kept[k] += qs
        for k, n in counts.items():
            if len(kept[k]) < n:
                title = deck_map.sections[k].title
                log.warning(
                    "quiz: section %r has %d/%d questions after a retry", title, len(kept[k]), n
                )

    ordered = [q for k in sorted(kept) for q in kept[k]]  # in deck order
    return [place_answer(q, n % N_OPTIONS) for n, q in enumerate(ordered)]


def save_quiz(quiz: list[QuizQuestion], out_dir: Path) -> Path:
    """Write quiz.json and quiz.md; return the JSON path."""
    path = out_dir / "quiz.json"
    path.write_text(
        json.dumps([q.model_dump() for q in quiz], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "quiz.md").write_text("\n".join(quiz_lines(quiz)), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Quiz: practice questions for a deck")
    parser.add_argument("pdf", help="the PDF you already ran slide-run on")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    paths = [out_dir / n for n in ("deck_map.json", "explanations.json", "summary.md")]
    if missing := [p.name for p in paths if not p.exists()]:
        raise SystemExit(f"Missing {', '.join(missing)}: run slide-run first.")
    deck_map = DeckMap.model_validate_json(paths[0].read_text(encoding="utf-8"))
    items = json.loads(paths[1].read_text(encoding="utf-8"))
    explanations = {x["slide_index"]: SlideExplanation.model_validate(x) for x in items}
    summary = paths[2].read_text(encoding="utf-8")

    tracker = CostTracker()
    quiz = write_quiz(LLMClient(tracker), deck_map, explanations, summary)
    save_quiz(quiz, out_dir)
    tracker.save(out_dir / "quiz_cost.json")

    answers = Counter("ABCD"[q.answer_index] for q in quiz)
    wanted = sum(question_counts(deck_map).values())
    print(f"{len(quiz)}/{wanted} questions | correct answers: {dict(sorted(answers.items()))}")
    print(f"cost ${tracker.total_usd:.3f} | -> {out_dir / 'quiz.md'}")


if __name__ == "__main__":
    main()
