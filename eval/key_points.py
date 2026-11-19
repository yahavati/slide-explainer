"""Key points for evaluation: write a template from a deck, read the hand-written points.

uv run python -m eval.key_points <pdf>  ->  eval/data/<pdf name>/key_points.md
"""

import argparse
import re
from pathlib import Path

from slide_explainer.config import OUTPUT_DIR
from slide_explainer.ingest.pdf_extractor import extract_pdf
from slide_explainer.schemas import Slide

DATA_DIR = Path(__file__).parent / "data"
PREVIEW_CHARS = 300  # enough slide text to recognize the slide


def template(deck: str, slides: list[Slide]) -> str:
    lines = [
        f"# Key points: {deck}",
        "",
        'Write 2-4 key points under each teaching slide, one per "- " line.',
        "Leave a slide empty if it has nothing to learn (title, agenda).",
        "",
    ]
    for s in slides:
        preview = " ".join(s.raw_text.split())[:PREVIEW_CHARS]  # one line, no line breaks
        lines += [f"## Slide {s.index}", f"> {preview}", "", "- ", ""]
    return "\n".join(lines)


def read_key_points(path: Path) -> dict[int, list[str]]:
    """slide -> its key points. Empty bullets and slides without points are left out."""
    points: dict[int, list[str]] = {}
    slide = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := re.match(r"## Slide (\d+)", line):
            slide = int(m.group(1))
        elif slide is not None and line.startswith("- ") and line[2:].strip():
            points.setdefault(slide, []).append(line[2:].strip())
    return points


def strip_previews(text: str) -> str:
    """Remove the '> ' slide-text previews (copied from the deck) before committing:
    only the hand-written points go into git. The points themselves are unchanged."""
    lines = [line for line in text.splitlines() if not line.startswith(">")]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a key-points template for a test deck")
    parser.add_argument("pdf", nargs="?", help="path to the PDF deck")
    parser.add_argument("--strip", metavar="KEY_POINTS_MD", help="remove the slide previews")
    args = parser.parse_args()
    if args.strip:
        md = Path(args.strip)
        md.write_text(strip_previews(md.read_text(encoding="utf-8")), encoding="utf-8")
        print(f"previews removed -> {md}")
        return
    if not args.pdf:
        parser.error("give a PDF, or --strip with a key_points.md")
    deck = Path(args.pdf).stem
    path = DATA_DIR / deck / "key_points.md"
    if path.exists():  # never overwrite hand-written work
        raise SystemExit(f"{path} already exists; delete it first to start over.")

    # free: no LLM, and the same slide numbers as slide-run (overlay pages merged)
    slides = extract_pdf(args.pdf, OUTPUT_DIR / deck)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template(deck, slides), encoding="utf-8")
    print(f"{len(slides)} slides -> {path}")


if __name__ == "__main__":
    main()
