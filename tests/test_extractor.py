import json
from pathlib import Path

import pymupdf

from slide_explainer.ingest.pdf_extractor import extract_pdf, save_slides

PAGE_TEXTS = ["Intro to Neural Networks", "Backpropagation", "רשתות נוירונים"]


def make_pdf(path: Path) -> None:
    doc = pymupdf.open()
    for text in PAGE_TEXTS:
        page = doc.new_page()
        # Built-in PDF fonts have no Hebrew glyphs; insert_htmlbox picks a font that does.
        page.insert_htmlbox(pymupdf.Rect(72, 72, 500, 200), f"<p>{text}</p>")
    doc.save(path)
    doc.close()


def test_extract_pdf(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)

    slides = extract_pdf(pdf, tmp_path / "out")

    # Different titles and no footer counters -> nothing is merged.
    assert [s.index for s in slides] == [1, 2, 3]
    for slide, expected in zip(slides, PAGE_TEXTS, strict=True):
        assert slide.source_pages == [slide.index]
        assert Path(slide.image_path).is_file()
        assert Path(slide.image_path).name == f"page_{slide.index:03d}.png"
        assert expected in slide.raw_text


def test_save_slides_keeps_hebrew(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_pdf(pdf)
    slides = extract_pdf(pdf, tmp_path / "out")

    path = save_slides(slides, tmp_path / "out")

    text = path.read_text(encoding="utf-8")
    assert "רשתות נוירונים" in text  # stored as readable Hebrew, not ר escapes
    assert len(json.loads(text)) == 3


RED, GREEN, BLACK = (1, 0, 0), (0, 0.6, 0), (0, 0, 0)


def make_walkthrough_pdf(path: Path) -> None:
    """Title page + one Beamer-like slide (counter '2/2') whose search tree evolves over 3 pages."""
    node_b_fill = [RED, GREEN, GREEN]
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "My Deck")
    for step in range(3):
        page = doc.new_page()
        page.insert_text((72, 72), "Run example")
        page.insert_text((500, 820), "2/2")
        page.draw_circle((150, 300), 20, color=BLACK, fill=RED)  # node A, never changes
        page.draw_circle((250, 300), 20, color=BLACK, fill=node_b_fill[step])
        if step == 2:
            page.draw_circle((350, 300), 20, color=BLACK, fill=GREEN)  # node C appears
    doc.save(path)
    doc.close()


def test_extract_pdf_detects_walkthrough(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_walkthrough_pdf(pdf)

    slides = extract_pdf(pdf, tmp_path / "out")

    assert [s.source_pages for s in slides] == [[1], [2, 3, 4]]
    walk = slides[1]
    assert walk.is_walkthrough
    assert len(walk.step_image_paths) == 3
    assert all(Path(p).is_file() for p in walk.step_image_paths)


def test_extract_pdf_no_merge(tmp_path):
    pdf = tmp_path / "deck.pdf"
    make_walkthrough_pdf(pdf)
    assert len(extract_pdf(pdf, tmp_path / "out", merge_overlays=False)) == 4
