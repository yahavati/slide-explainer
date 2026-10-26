"""Single-call baseline: the whole deck in one request -> explanations, summary and quiz.

The comparison point for the multi-agent system (week 4 evaluation).
"""

import argparse
import time
from pathlib import Path

from slide_explainer.config import OUTPUT_DIR
from slide_explainer.ingest.pdf_extractor import extract_pdf, save_slides
from slide_explainer.llm.client import Content, LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import BaselineResult, Slide

PROMPT = (Path(__file__).parent / "prompts" / "baseline.md").read_text(encoding="utf-8")


def build_content(slides: list[Slide]) -> Content:
    """Each slide: a header with its merged text, then its step images (same input as agents)."""
    content: Content = []
    for slide in slides:
        images = slide.step_image_paths or [slide.image_path]
        content.append(f"--- Slide {slide.index} ({len(images)} image(s)) ---\n{slide.raw_text}")
        content.extend(Path(p) for p in images)
    return content


def run_baseline(
    pdf_path: str | Path, out_dir: str | Path, client: LLMClient | None = None
) -> BaselineResult:
    out_dir = Path(out_dir)
    slides = extract_pdf(pdf_path, out_dir)
    save_slides(slides, out_dir)
    client = client or LLMClient(CostTracker())

    result = client.structured("baseline", PROMPT, build_content(slides), BaselineResult)

    # A skipped slide is a real baseline weakness to measure, so warn instead of retrying.
    missing = {s.index for s in slides} - {e.slide_index for e in result.explanations}
    if missing:
        print(f"WARNING: no explanation for slides {sorted(missing)}")
    (out_dir / "baseline.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "baseline.md").write_text(to_markdown(result), encoding="utf-8")
    client.tracker.save(out_dir / "baseline_cost.json")
    return result


def to_markdown(result: BaselineResult) -> str:
    lines = ["# Baseline explanations", ""]
    for e in result.explanations:
        lines += [f"## Slide {e.slide_index}: {e.title}", "", e.explanation, ""]
        lines += [f"- {p}" for p in e.key_points] + [""]
        lines += [f"**{term}**: {meaning}  " for term, meaning in e.terms.items()] + [""]
    lines += ["# Summary", "", result.summary, "", "# Quiz", ""]
    for i, q in enumerate(result.quiz, start=1):
        lines.append(f"{i}. {q.question}")
        lines += [f"   {chr(ord('A') + j)}. {opt}" for j, opt in enumerate(q.options)]
        answer = chr(ord("A") + q.answer_index)
        lines += [f"   Answer: {answer} (slides {q.source_slides})", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Single-call baseline: whole deck in one request")
    parser.add_argument("pdf", help="path to the PDF deck")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    start = time.perf_counter()
    tracker = CostTracker()
    result = run_baseline(args.pdf, out_dir, LLMClient(tracker))
    seconds = time.perf_counter() - start
    print(f"{len(result.explanations)} explanations, {len(result.quiz)} quiz questions")
    print(f"cost ${tracker.total_usd:.3f} | {seconds:.0f}s | -> {out_dir / 'baseline.md'}")


if __name__ == "__main__":
    main()
