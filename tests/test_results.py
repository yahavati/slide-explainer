"""The finished files the browser reads (deck.json, export.md, pages/)."""

import json

from slide_explainer import results


def write_outputs(folder):
    """The files save_results writes for a one-slide deck (only the ones deck.json needs)."""
    slide = {
        "index": 1,
        "image_path": "C:\\out\\deck\\pages\\page_001.png",  # a Windows disk path
        "step_image_paths": ["C:\\out\\deck\\pages\\page_001.png"],
    }
    deck_map = {
        "deck_title": "חיפוש מיודע",
        "main_topic": "t",
        "audience_level": "intro",
        "sections": [],
        "key_concepts": [],
        "slide_roles": {},
        "depends_on": {},
    }
    explanation = {"slide_index": 1, "title": "Hi", "explanation": "Hello.", "key_points": []}
    for name, data in {
        "slides.json": [slide],
        "deck_map.json": deck_map,
        "explanations.json": [{**explanation, "terms": {}}],
        "transitions.json": [],
        "quiz.json": [],
    }.items():
        (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (folder / "summary.md").write_text("sum", encoding="utf-8")


def test_write_public_files(tmp_path):
    write_outputs(tmp_path)

    results.write_public_files(tmp_path)

    deck = json.loads((tmp_path / "deck.json").read_text(encoding="utf-8"))
    assert deck["slides"][0]["image_path"] == "pages/page_001.png"  # a path for the browser
    assert deck["slides"][0]["step_image_paths"] == ["pages/page_001.png"]
    assert deck["deck_map"]["deck_title"] == "חיפוש מיודע" and deck["summary"] == "sum"
    export = (tmp_path / "export.md").read_text(encoding="utf-8")
    assert export.startswith("# חיפוש מיודע") and "## Slide 1: Hi" in export
    assert results.export_title(tmp_path) == "חיפוש מיודע.md"


def test_only_results_are_public():
    assert results.is_public("deck.json") and results.is_public("export.md")
    assert results.is_public("pages/page_001.png")
    assert not results.is_public("input.pdf") and not results.is_public("job.json")


def test_attachment_header_keeps_a_hebrew_name():
    header = results.attachment("חיפוש מיודע.md")
    assert header.startswith("attachment; filename=\"deck.md\"; filename*=UTF-8''")
    assert "%D7%97" in header  # ח, %-encoded as UTF-8
