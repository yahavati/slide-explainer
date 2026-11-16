"""Transitions: code decides each transition's kind from the deck map; a cheap model writes it."""

import argparse
import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from slide_explainer.config import MAX_CONCURRENCY, OUTPUT_DIR
from slide_explainer.export import lecture_markdown
from slide_explainer.llm.client import Content, LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckMap, SlideExplanation, Transition, TransitionKind

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).parent.parent / "prompts" / "transitions.md").read_text(encoding="utf-8")
WORD_LIMITS: dict[TransitionKind, int] = {
    "deck_intro": 60,
    "continue": 30,
    "new_section": 80,
    "return": 30,
    "deck_outro": 60,
}


def section_number(deck_map: DeckMap, slide: int) -> int:
    """Position of the slide's section in the deck (0 = first section)."""
    return next(
        k for k, s in enumerate(deck_map.sections) if s.first_slide <= slide <= s.last_slide
    )


def plan_transitions(deck_map: DeckMap, n_slides: int) -> list[Transition]:
    """Which kind of transition goes before each slide. Text is still empty."""
    plan = [Transition(before_slide=1, kind="deck_intro")]
    returned: set[int] = set()  # sections that already used their one "return"
    for i in range(2, n_slides + 1):
        prev, cur = section_number(deck_map, i - 1), section_number(deck_map, i)
        if cur != prev:
            plan.append(
                Transition(
                    before_slide=i,
                    kind="new_section",
                    closes_section=deck_map.sections[prev].title,
                    opens_section=deck_map.sections[cur].title,
                )
            )
            continue
        # Earlier slides this one relies on, 2+ sections back (the previous section is fresh).
        far = [d for d in deck_map.depends_on.get(i, []) if section_number(deck_map, d) <= cur - 2]
        if far and cur not in returned:
            returned.add(cur)
            plan.append(Transition(before_slide=i, kind="return", return_to_slide=max(far)))
        else:
            plan.append(Transition(before_slide=i, kind="continue"))
    plan.append(Transition(before_slide=n_slides + 1, kind="deck_outro"))
    return plan


def slide_brief(label: str, i: int, explanations: dict[int, SlideExplanation]) -> str:
    """A slide as a title + key points: enough to bridge, far cheaper than the explanation."""
    e = explanations.get(i)
    if e is None:
        return f"{label} slide {i}: (not explained)"
    points = "\n".join(f"- {p}" for p in e.key_points)
    return f"{label} slide {i}: {e.title}\n{points}"


def build_content(
    t: Transition, deck_map: DeckMap, explanations: dict[int, SlideExplanation]
) -> Content:
    """Only what this kind of transition needs."""
    if t.kind == "deck_intro":
        position = "the very start of the lecture, before slide 1"
    elif t.kind == "deck_outro":
        position = f"the very end of the lecture, after the last slide ({t.before_slide - 1})"
    else:
        position = (
            f"the reader has just finished slide {t.before_slide - 1}; "
            f"your text appears right before slide {t.before_slide}'s explanation"
        )
    parts: Content = [
        f"Deck: {deck_map.deck_title}\nTopic: {deck_map.main_topic}\n"
        f"Transition kind: {t.kind}\n"
        f"Position: {position}\n"
        f"Length: at most {WORD_LIMITS[t.kind]} words, one paragraph"
    ]
    if t.kind in ("deck_intro", "deck_outro"):
        parts.append(
            "Sections:\n"
            + "\n".join(
                f"- {s.title} (slides {s.first_slide}-{s.last_slide}): {s.summary}"
                for s in deck_map.sections
            )
        )
    if t.kind == "new_section":
        closed = deck_map.sections[section_number(deck_map, t.before_slide - 1)]
        opened = deck_map.sections[section_number(deck_map, t.before_slide)]
        parts.append(
            f"Section ending: {closed.title}: {closed.summary}\n"
            f"Section starting: {opened.title}: {opened.summary}"
        )
    if t.kind == "return":
        parts.append(slide_brief("Earlier", t.return_to_slide, explanations))
    if t.kind != "deck_intro":
        parts.append(slide_brief("Previous", t.before_slide - 1, explanations))
    if t.kind != "deck_outro":
        parts.append(slide_brief("Next", t.before_slide, explanations))
    return parts


def problem(kind: TransitionKind, text: str) -> str | None:
    """Why a written transition breaks the rules, or None if it is fine."""
    if "\n" in text:  # e.g. a planning note, a blank line, then the transition
        return "more than one paragraph"
    words = len(text.split())
    if words > WORD_LIMITS[kind] * 1.5:  # some slack: retry only clear overruns
        return f"too long ({words} words)"
    return None


def write_transition(
    client: LLMClient,
    t: Transition,
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
) -> Transition:
    """Write the text; if it breaks the rules, retry once with the reason, then keep it."""
    content = build_content(t, deck_map, explanations)
    text = client.complete("transition", PROMPT, content).strip()
    if issue := problem(t.kind, text):
        content = content + [
            f"Your previous answer was rejected: {issue}. Write it again: only the "
            f"transition text, one paragraph, at most {WORD_LIMITS[t.kind]} words."
        ]
        text = client.complete("transition", PROMPT, content).strip()
        if issue := problem(t.kind, text):
            # Drafts end with the corrected version, so the last paragraph is the best guess.
            text = text.split("\n")[-1].strip() if "\n" in text else text
            log.warning(
                "transitions: before slide %d still %s; kept the last paragraph",
                t.before_slide,
                issue,
            )
    return t.model_copy(update={"text": text})


def write_all(
    client: LLMClient,
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
    n_slides: int,
) -> dict[int, Transition]:
    """Plan in code, write in parallel. A failed transition is logged and left out."""

    def run(t: Transition) -> Transition | None:
        try:
            return write_transition(client, t, deck_map, explanations)
        except Exception as error:  # a missing bridge sentence must not stop the lecture
            log.error("transitions: before slide %d failed: %s", t.before_slide, error)
            return None

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        results = list(pool.map(run, plan_transitions(deck_map, n_slides)))
    return {t.before_slide: t for t in results if t is not None}


def save_transitions(transitions: dict[int, Transition], out_dir: Path) -> Path:
    """Write transitions.json in order; return its path."""
    path = out_dir / "transitions.json"
    data = [transitions[i].model_dump() for i in sorted(transitions)]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Transitions: weave explanations into a lecture")
    parser.add_argument("pdf", help="the PDF you already ran slide-run on")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    map_path, expl_path = out_dir / "deck_map.json", out_dir / "explanations.json"
    if not (map_path.exists() and expl_path.exists()):
        raise SystemExit(f"Missing {map_path.name} or {expl_path.name}: run slide-run first.")
    deck_map = DeckMap.model_validate_json(map_path.read_text(encoding="utf-8"))
    items = json.loads(expl_path.read_text(encoding="utf-8"))
    explanations = {x["slide_index"]: SlideExplanation.model_validate(x) for x in items}
    n_slides = max(s.last_slide for s in deck_map.sections)

    tracker = CostTracker()
    transitions = write_all(LLMClient(tracker), deck_map, explanations, n_slides)
    save_transitions(transitions, out_dir)
    lecture = out_dir / "lecture.md"
    lecture.write_text(
        lecture_markdown(deck_map, explanations, transitions, n_slides), encoding="utf-8"
    )
    tracker.save(out_dir / "transitions_cost.json")

    kinds = Counter(t.kind for t in transitions.values())
    print(f"{len(transitions)}/{n_slides + 1} transitions: {dict(kinds)}")
    print(f"cost ${tracker.total_usd:.4f} | -> {lecture}")


if __name__ == "__main__":
    main()
