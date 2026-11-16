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
from slide_explainer.schemas import (
    DeckMap,
    SlideExplanation,
    Transition,
    TransitionKind,
    TransitionTexts,
)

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


def group_by_section(plan: list[Transition], deck_map: DeckMap) -> list[list[Transition]]:
    """Intro alone, one group per section, outro alone: a group is written in one call,
    so the model sees its own openings and can vary them."""
    groups: dict[str | int, list[Transition]] = {}
    for t in plan:
        if t.kind in ("deck_intro", "deck_outro"):
            key: str | int = t.kind
        else:
            key = section_number(deck_map, t.before_slide)
        groups.setdefault(key, []).append(t)
    return list(groups.values())  # dicts keep insertion order: intro, sections, outro


def slide_brief(i: int, explanations: dict[int, SlideExplanation]) -> str:
    """A slide as a title + key points: enough to bridge, far cheaper than the explanation."""
    e = explanations.get(i)
    if e is None:
        return f"Slide {i}: (not explained)"
    points = "\n".join(f"- {p}" for p in e.key_points)
    return f"Slide {i}: {e.title}\n{points}"


def position(t: Transition) -> str:
    if t.kind == "deck_intro":
        return "the very start of the lecture, before slide 1"
    if t.kind == "deck_outro":
        return f"the very end of the lecture, after the last slide ({t.before_slide - 1})"
    return (
        f"the reader has just finished slide {t.before_slide - 1}; "
        f"the text appears right before slide {t.before_slide}'s explanation"
    )


def transition_request(t: Transition, deck_map: DeckMap) -> str:
    """One item of the to-do list: which transition, its kind, position and limit."""
    lines = [
        f"- before slide {t.before_slide} | kind: {t.kind} | at most {WORD_LIMITS[t.kind]} words",
        f"  position: {position(t)}",
    ]
    if t.kind == "new_section":
        closed = deck_map.sections[section_number(deck_map, t.before_slide - 1)]
        opened = deck_map.sections[section_number(deck_map, t.before_slide)]
        lines.append(f"  closes: {closed.title}: {closed.summary}")
        lines.append(f"  opens: {opened.title}: {opened.summary}")
    if t.kind == "return":
        lines.append(f"  recalls: slide {t.return_to_slide}")
    return "\n".join(lines)


def build_content(
    group: list[Transition], deck_map: DeckMap, explanations: dict[int, SlideExplanation]
) -> Content:
    """The deck, the notes on every slide the group touches, then the transitions to write."""
    parts: Content = [f"Deck: {deck_map.deck_title}\nTopic: {deck_map.main_topic}"]
    if any(t.kind in ("deck_intro", "deck_outro") for t in group):
        parts.append(
            "Sections:\n"
            + "\n".join(
                f"- {s.title} (slides {s.first_slide}-{s.last_slide}): {s.summary}"
                for s in deck_map.sections
            )
        )
    slides: set[int] = set()
    for t in group:
        if t.kind != "deck_intro":
            slides.add(t.before_slide - 1)  # the slide just finished
        if t.kind != "deck_outro":
            slides.add(t.before_slide)  # the slide coming next
        if t.return_to_slide is not None:
            slides.add(t.return_to_slide)
    parts.append(
        "Slide notes:\n\n" + "\n\n".join(slide_brief(i, explanations) for i in sorted(slides))
    )
    parts.append(
        "Transitions to write, in reading order:\n"
        + "\n".join(transition_request(t, deck_map) for t in group)
    )
    return parts


def problem(kind: TransitionKind, text: str) -> str | None:
    """Why a written transition breaks the rules, or None if it is fine."""
    if "\n" in text:  # e.g. a planning note, a blank line, then the transition
        return "more than one paragraph"
    words = len(text.split())
    if words > WORD_LIMITS[kind] * 1.5:  # some slack: retry only clear overruns
        return f"too long ({words} words)"
    return None


def ask(client: LLMClient, content: Content) -> dict[int, str]:
    result = client.structured("transition", PROMPT, content, TransitionTexts)
    return {x.before_slide: x.text.strip() for x in result.transitions}


def check(group: list[Transition], texts: dict[int, str]) -> dict[int, str]:
    """before_slide -> what is wrong, for every transition of the group that is not fine."""
    issues = {}
    for t in group:
        if t.before_slide not in texts:
            issues[t.before_slide] = "missing"
        elif issue := problem(t.kind, texts[t.before_slide]):
            issues[t.before_slide] = issue
    return issues


def write_group(
    client: LLMClient,
    group: list[Transition],
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
) -> list[Transition]:
    """Write a group in one call; retry once for the broken ones, then keep what we have."""
    content = build_content(group, deck_map, explanations)
    texts = ask(client, content)
    if issues := check(group, texts):
        listed = "\n".join(f"- before slide {i}: {msg}" for i, msg in issues.items())
        retry = content + [
            f"Your previous answer had problems:\n{listed}\n"
            "Return the full list again: fix these and keep the others as they were."
        ]
        fixed = ask(client, retry)
        texts.update({i: fixed[i] for i in issues if i in fixed})
        for i, msg in check(group, texts).items():
            log.warning("transitions: before slide %d still %s after a retry", i, msg)

    written = []
    for t in group:
        text = texts.get(t.before_slide)
        if text is None:  # still missing: the lecture just has no line here
            continue
        if "\n" in text:  # drafts end with the corrected version
            text = text.split("\n")[-1].strip()
        written.append(t.model_copy(update={"text": text}))
    return written


def write_all(
    client: LLMClient,
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
    n_slides: int,
) -> dict[int, Transition]:
    """Plan in code, write one group per call, groups in parallel. A failed group is logged
    and left out."""

    def run(group: list[Transition]) -> list[Transition]:
        try:
            return write_group(client, group, deck_map, explanations)
        except Exception as error:  # missing bridge sentences must not stop the lecture
            slides = [t.before_slide for t in group]
            log.error("transitions: group before slides %s failed: %s", slides, error)
            return []

    groups = group_by_section(plan_transitions(deck_map, n_slides), deck_map)
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        results = list(pool.map(run, groups))
    return {t.before_slide: t for group in results for t in group}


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
