"""Evaluation metrics. Coverage: the share of hand-written key points an explanation covers.

uv run python -m eval.metrics <deck name>   (after slide-run and slide-baseline on that deck)
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel

from eval.key_points import DATA_DIR, read_key_points
from slide_explainer.config import MAX_CONCURRENCY, OUTPUT_DIR
from slide_explainer.export import explanation_lines
from slide_explainer.llm.client import LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import BaselineResult, SlideExplanation

COVERAGE_PROMPT = (Path(__file__).parent / "prompts" / "coverage_judge.md").read_text(
    encoding="utf-8"
)
SYSTEMS = ["baseline", "no_critic", "full"]


class PointVerdict(BaseModel):
    point: int  # the key point's number (1-based)
    covered: bool


class CoverageJudgment(BaseModel):
    verdicts: list[PointVerdict]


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Coverage of hand-written key points")
    parser.add_argument("deck", help="deck name (the folder under eval/data and outputs)")
    args = parser.parse_args()
    key_points = read_key_points(DATA_DIR / args.deck / "key_points.md")
    out_dir = OUTPUT_DIR / args.deck

    tracker = CostTracker()
    client = LLMClient(tracker)
    report = {}
    for system in SYSTEMS:
        explanations = load_system(out_dir, system)
        if explanations is None:
            print(f"{system}: not run, skipped")
            continue
        verdicts = coverage(client, key_points, explanations)
        report[system] = {"coverage": score(verdicts), "verdicts": verdicts}
        print(f"{system}: coverage {score(verdicts):.0%}")

    (out_dir / "eval_coverage.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    tracker.save(out_dir / "eval_coverage_cost.json")
    print(f"judge cost ${tracker.total_usd:.3f} -> {out_dir / 'eval_coverage.json'}")


if __name__ == "__main__":
    main()
