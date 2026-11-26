import argparse
import json
from pathlib import Path

import pymupdf

from slide_explainer.config import DPI, MAX_PAGES, MAX_UPLOAD_MB, OUTPUT_DIR
from slide_explainer.ingest.overlays import PageInfo, build_slides
from slide_explainer.schemas import Slide

MIN_SHAPE_PT = 12  # smaller on both sides = bullet points and other decoration
FULL_WIDTH_SHARE = 0.9  # at least this wide = header/footer bars, backgrounds, Beamer blocks


def figure_signature(page: pymupdf.Page) -> frozenset:
    """Comparable set of the page's figure items: drawings by geometry + colour, images by hash."""
    page_width = page.rect.width

    def is_figure(rect: pymupdf.Rect) -> bool:
        tiny = rect.width < MIN_SHAPE_PT and rect.height < MIN_SHAPE_PT
        return not tiny and rect.width < FULL_WIDTH_SHARE * page_width

    def rgb(color) -> tuple | None:
        return tuple(round(c, 2) for c in color) if color else None

    items = set()
    for d in page.get_drawings():
        r = d["rect"]
        if is_figure(r):
            box = (round(r.x0), round(r.y0), round(r.x1), round(r.y1))
            items.add((*box, rgb(d.get("fill")), rgb(d.get("color"))))
    # Images are keyed by content, not position, so a moved/resized picture is not a "change".
    for img in page.get_image_info(hashes=True):
        if is_figure(pymupdf.Rect(img["bbox"])):
            items.add(("img", img["digest"]))
    return frozenset(items)


def pdf_problem(data: bytes) -> str | None:
    """Why this upload cannot be explained, or None if it is fine. Costs nothing: no LLM."""
    if not data:
        return "The file is empty."
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        return f"The file is larger than {MAX_UPLOAD_MB} MB."
    if not data.startswith(b"%PDF"):  # every real PDF starts with this
        return "This file is not a PDF."
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                return "This PDF is password-protected. Please upload it without a password."
            if doc.page_count == 0:
                return "This PDF has no pages."
            if doc.page_count > MAX_PAGES:
                return f"This PDF has {doc.page_count} pages; the limit is {MAX_PAGES}."
    except (pymupdf.FileDataError, pymupdf.EmptyFileError):
        return "This PDF is damaged and cannot be opened."
    return None


def extract_pdf(
    pdf_path: str | Path, out_dir: str | Path, merge_overlays: bool = True
) -> list[Slide]:
    """Render every PDF page to a PNG, then merge overlay pages into slides."""
    pages_dir = Path(out_dir) / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)

    pages = []
    with pymupdf.open(Path(pdf_path)) as doc:
        for number, page in enumerate(doc, start=1):
            image_path = pages_dir / f"page_{number:03d}.png"
            page.get_pixmap(dpi=DPI).save(image_path)
            lines = tuple(
                line.strip() for line in page.get_text("text").splitlines() if line.strip()
            )
            pages.append(PageInfo(number, lines, figure_signature(page), str(image_path)))
    return build_slides(pages, merge=merge_overlays)


def save_slides(slides: list[Slide], out_dir: str | Path) -> Path:
    path = Path(out_dir) / "slides.json"
    data = [s.model_dump() for s in slides]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="PDF -> slide PNGs + text")
    parser.add_argument("pdf", help="path to the PDF deck")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    parser.add_argument("--no-merge", action="store_true", help="one slide per PDF page")
    args = parser.parse_args()

    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem
    slides = extract_pdf(args.pdf, out_dir, merge_overlays=not args.no_merge)
    path = save_slides(slides, out_dir)
    n_pages = sum(len(s.source_pages) for s in slides)
    n_walk = sum(s.is_walkthrough for s in slides)
    n_replaced = sum(s.last_page_missing_text for s in slides)
    print(
        f"{n_pages} pages -> {len(slides)} slides "
        f"({n_walk} walkthroughs, {n_replaced} with replaced content) -> {path}"
    )


if __name__ == "__main__":
    main()
