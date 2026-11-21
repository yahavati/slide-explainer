"""Evaluation metrics, per system (baseline, no_critic, full).

Coverage: the share of hand-written key points an explanation covers.
Faithfulness: claims an independent judge finds contradicted by, or missing from, the slide.

uv run python -m eval.metrics <deck name> [--metric coverage|faithfulness]
(after slide-run and slide-baseline on that deck)
"""

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from eval.key_points import DATA_DIR, read_key_points
from slide_explainer.agents import critic
from slide_explainer.config import (
    AGENT_MODELS,
    CHEAP_MODEL,
    MAPPER_IMAGE_MAX_EDGE,
    MAX_CONCURRENCY,
    OUTPUT_DIR,
    ModelConfig,
)
from slide_explainer.export import explanation_lines
from slide_explainer.llm.client import Content, LLMClient, SmallImage
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import BaselineResult, DeckMap, Slide, SlideExplanation

# Judges live here, not in the product's config. Neither the explainer (Opus) nor the
# critic (Haiku) judges faithfulness, so no model grades its own work.
JUDGE_MODEL = "claude-sonnet-5-5"  # $2 / $10 per 1M tokens
JUDGES = {
    "judge_coverage": ModelConfig(CHEAP_MODEL, effort="low", max_tokens=2000),
    # thinking: without a scratchpad, the judge listed claims and then retracted them in place
    "judge_faithfulness": ModelConfig(JUDGE_MODEL, max_tokens=16000, thinking=True),
}
# LLMClient finds an agent's settings by name in AGENT_MODELS; the judges are added only
# when the eval is loaded, so the product never sees them.
AGENT_MODELS.update(JUDGES)

PROMPTS = Path(__file__).parent / "prompts"
COVERAGE_PROMPT = (PROMPTS / "coverage_judge.md").read_text(encoding="utf-8")
FAITHFULNESS_PROMPT = (PROMPTS / "faithfulness_judge.md").read_text(encoding="utf-8")
SYSTEMS = ["baseline", "no_critic", "full"]
# "slide 3", "slides 27 and 30", "slides 4, 5", Hebrew "שקף 3" / "שקפים 3 ו-4"
SLIDE_REF = re.compile(r"(?:[Ss]lides?|שקפים|שקף)\s+(\d+(?:\s*(?:,|and|-|–|ו-?)\s*\d+)*)")


class PointVerdict(BaseModel):
    point: int  # the key point's number (1-based)
    covered: bool


class CoverageJudgment(BaseModel):
    verdicts: list[PointVerdict]


class Problem(BaseModel):
    claim: str  # a short quote from the explanation
    slide_shows: str  # what the slide says; written BEFORE kind, so the verdict follows the check
    # added = correct, not on the slide; fine = no problem after checking (dropped in code)
    kind: Literal["contradiction", "wrong", "added", "fine"]


class FaithfulnessJudgment(BaseModel):
    problems: list[Problem]


def load_system(out_dir: Path, system: str) -> dict[int, SlideExplanation] | None:
    """A system's explanations from a run folder, or None if that system was not run."""
    if system == "baseline":
        path = out_dir / "baseline.json"
        if not path.exists():
            return None
        result = BaselineResult.model_validate_json(path.read_text(encoding="utf-8"))
        return {e.slide_index: e for e in result.explanations}
    name = {"no_critic": "explanations_first_pass.json", "full": "explanations.json"}[system]
    path = out_dir / name
    if not path.exists():
        return None
    items = json.loads(path.read_text(encoding="utf-8"))
    return {x["slide_index"]: SlideExplanation.model_validate(x) for x in items}


# --- Coverage ---


def judge_slide(
    client: LLMClient, points: list[str], explanation: SlideExplanation | None
) -> list[bool]:
    """One verdict per key point. No explanation: nothing is covered, and no call is made."""
    if explanation is None:
        return [False] * len(points)
    numbered = "\n".join(f"{k}. {p}" for k, p in enumerate(points, start=1))
    content = [
        "Explanation:\n" + "\n".join(explanation_lines(explanation)),
        f"Key points:\n{numbered}",
    ]
    result = client.structured("judge_coverage", COVERAGE_PROMPT, content, CoverageJudgment)
    verdicts = {v.point: v.covered for v in result.verdicts}
    # a point the judge skipped counts as not covered: strict, never inflates the score
    return [verdicts.get(k, False) for k in range(1, len(points) + 1)]


def coverage(
    client: LLMClient,
    key_points: dict[int, list[str]],
    explanations: dict[int, SlideExplanation],
) -> dict[int, list[bool]]:
    """slide -> verdicts for its key points, slides judged in parallel."""

    def run(slide: int) -> tuple[int, list[bool]]:
        return slide, judge_slide(client, key_points[slide], explanations.get(slide))

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        return dict(pool.map(run, sorted(key_points)))


def score(verdicts: dict[int, list[bool]]) -> float:
    """Share of all key points covered (each point counts once, not each slide)."""
    flat = [v for vs in verdicts.values() for v in vs]
    return sum(flat) / len(flat) if flat else 0.0


def run_coverage(client: LLMClient, deck: str, out_dir: Path) -> dict:
    key_points = read_key_points(DATA_DIR / deck / "key_points.md")
    report = {}
    for system in SYSTEMS:
        explanations = load_system(out_dir, system)
        if explanations is None:
            print(f"{system}: not run, skipped")
            continue
        verdicts = coverage(client, key_points, explanations)
        report[system] = {"coverage": score(verdicts), "verdicts": verdicts}
        print(f"{system}: coverage {score(verdicts):.0%}")
    return report


# --- Faithfulness ---


def mentioned_slides(explanation: SlideExplanation) -> set[int]:
    """Slide numbers the explanation mentions."""
    text = "\n".join(explanation_lines(explanation))
    return {int(n) for m in SLIDE_REF.finditer(text) for n in re.findall(r"\d+", m.group(1))}


def mentioned_content(
    slide: Slide,
    explanation: SlideExplanation,
    deck_map: DeckMap,
    slides_by_index: dict[int, Slide],
) -> Content:
    """Text + a small image of each mentioned slide the judge would not otherwise see.

    The baseline saw the whole deck, so its correct references must not look unsupported.
    """
    known = {slide.index, *deck_map.depends_on.get(slide.index, [])}
    parts: Content = []
    for i in sorted(mentioned_slides(explanation) - known):
        if i in slides_by_index:
            other = slides_by_index[i]
            parts += [
                f"--- Slide {i} (mentioned by the explanation) ---\n{other.raw_text}",
                SmallImage(Path(other.image_path), MAPPER_IMAGE_MAX_EDGE),
            ]
    return parts


def judge_faithfulness(
    client: LLMClient,
    slide: Slide,
    explanation: SlideExplanation,
    deck_map: DeckMap,
    slides_by_index: dict[int, Slide],
) -> list[Problem]:
    """Problems in one explanation. The judge sees exactly what the explainer saw."""
    content = critic.build_content(slide, explanation, deck_map, slides_by_index)
    # mentioned slides go before the explanation, which stays last
    content[-1:-1] = mentioned_content(slide, explanation, deck_map, slides_by_index)
    result = client.structured(
        "judge_faithfulness", FAITHFULNESS_PROMPT, content, FaithfulnessJudgment
    )
    # the judge often lists a claim and then clears it; "fine" lets it say so, and is dropped
    return [p for p in result.problems if p.kind != "fine"]


def faithfulness(
    client: LLMClient,
    slides: list[Slide],
    deck_map: DeckMap,
    explanations: dict[int, SlideExplanation],
) -> dict[int, list[Problem]]:
    """slide -> problems, for every explained slide, judged in parallel."""
    slides_by_index = {s.index: s for s in slides}

    def run(slide: Slide) -> tuple[int, list[Problem]]:
        explanation = explanations[slide.index]
        problems = judge_faithfulness(client, slide, explanation, deck_map, slides_by_index)
        return slide.index, problems

    to_judge = [s for s in slides if s.index in explanations]
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        return dict(pool.map(run, to_judge))


def words(explanation: SlideExplanation) -> int:
    """Words in everything the student reads: explanation, key points and terms."""
    return len(" ".join(explanation_lines(explanation)).split())


ERRORS = {"contradiction", "wrong"}  # "added" is correct background, counted apart


def faithfulness_scores(
    problems: dict[int, list[Problem]], explanations: dict[int, SlideExplanation]
) -> dict:
    """Per 100 words, so a longer explanation is neither rewarded nor punished for length."""
    total_words = sum(words(explanations[i]) for i in problems)
    flat = [p for ps in problems.values() for p in ps]
    errors = [p for p in flat if p.kind in ERRORS]

    def per_100(n: int) -> float:
        return 100 * n / total_words if total_words else 0.0

    return {
        "error_free_slides": sum(not any(p.kind in ERRORS for p in ps) for ps in problems.values())
        / len(problems),
        "errors_per_100_words": per_100(len(errors)),
        "added_per_100_words": per_100(len(flat) - len(errors)),
        "contradictions": sum(p.kind == "contradiction" for p in flat),
        "wrong": sum(p.kind == "wrong" for p in flat),
        "added": len(flat) - len(errors),
        "words": total_words,
    }


def run_faithfulness(client: LLMClient, out_dir: Path) -> dict:
    items = json.loads((out_dir / "slides.json").read_text(encoding="utf-8"))
    slides = [Slide.model_validate(x) for x in items]
    deck_map = DeckMap.model_validate_json((out_dir / "deck_map.json").read_text(encoding="utf-8"))
    report = {}
    for system in SYSTEMS:
        explanations = load_system(out_dir, system)
        if explanations is None:
            print(f"{system}: not run, skipped")
            continue
        problems = faithfulness(client, slides, deck_map, explanations)
        s = faithfulness_scores(problems, explanations)
        detail = {i: [p.model_dump() for p in ps] for i, ps in problems.items() if ps}
        report[system] = {**s, "problems": detail}
        print(
            f"{system}: error-free slides {s['error_free_slides']:.0%} | "
            f"errors / 100 words {s['errors_per_100_words']:.2f} "
            f"(contradictions {s['contradictions']}, wrong {s['wrong']}) | "
            f"added / 100 words {s['added_per_100_words']:.2f} ({s['added']}) | "
            f"{s['words']} words"
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the systems on one deck")
    parser.add_argument("deck", help="deck name (the folder under eval/data and outputs)")
    parser.add_argument("--metric", choices=["coverage", "faithfulness"], default="coverage")
    args = parser.parse_args()
    out_dir = OUTPUT_DIR / args.deck

    tracker = CostTracker()
    client = LLMClient(tracker)
    if args.metric == "coverage":
        report = run_coverage(client, args.deck, out_dir)
    else:
        report = run_faithfulness(client, out_dir)

    path = out_dir / f"eval_{args.metric}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tracker.save(out_dir / f"eval_{args.metric}_cost.json")
    print(f"judge cost ${tracker.total_usd:.3f} -> {path}")


if __name__ == "__main__":
    main()
