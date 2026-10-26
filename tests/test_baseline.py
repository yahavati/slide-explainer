import json
from pathlib import Path

from slide_explainer.baseline import build_content, run_baseline
from slide_explainer.llm.client import LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import Slide
from tests.test_extractor import make_walkthrough_pdf
from tests.test_llm_client import FakeProvider

# Explains only slide 1 of the 2-slide test deck, so slide 2 is reported missing.
ANSWER = {
    "explanations": [
        {
            "slide_index": 1,
            "title": "My Deck",
            "explanation": "Title slide.",
            "key_points": ["What the deck is about"],
            "terms": {},
        }
    ],
    "summary": "A tiny deck.",
    "quiz": [
        {
            "question": "What is node A?",
            "options": ["start", "goal", "dead end", "none"],
            "answer_index": 0,
            "source_slides": [2],
        }
    ],
}


def test_build_content_orders_text_then_step_images():
    slides = [
        Slide(index=1, image_path="p1.png", raw_text="Title"),
        Slide(
            index=2,
            image_path="p4.png",
            raw_text="Run example",
            step_image_paths=["p2.png", "p3.png", "p4.png"],
        ),
    ]
    content = build_content(slides)
    assert content == [
        "--- Slide 1 (1 image(s)) ---\nTitle",
        Path("p1.png"),  # no step images -> falls back to image_path
        "--- Slide 2 (3 image(s)) ---\nRun example",
        Path("p2.png"),
        Path("p3.png"),
        Path("p4.png"),
    ]


def test_run_baseline_writes_outputs_and_warns_on_missing_slides(tmp_path, capsys):
    pdf = tmp_path / "deck.pdf"
    make_walkthrough_pdf(pdf)
    provider = FakeProvider(json.dumps(ANSWER))
    out = tmp_path / "out"

    result = run_baseline(pdf, out, LLMClient(CostTracker(), provider))

    assert result.summary == "A tiny deck."
    assert "no explanation for slides [2]" in capsys.readouterr().out
    _, system, content = provider.calls[0]
    assert "teaching assistant" in system  # prompt file was loaded
    assert sum(isinstance(part, Path) for part in content) == 4  # 1 title + 3 walkthrough steps
    for name in ("slides.json", "baseline.json", "baseline.md", "baseline_cost.json"):
        assert (out / name).is_file()
    md = (out / "baseline.md").read_text(encoding="utf-8")
    assert "## Slide 1: My Deck" in md
    assert "Answer: A (slides [2])" in md
    cost = json.loads((out / "baseline_cost.json").read_text(encoding="utf-8"))
    assert cost["by_agent"]["baseline"]["calls"] == 1
