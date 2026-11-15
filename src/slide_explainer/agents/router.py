"""Router: a cheap model labels each slide's type so it can go to the right explainer."""

import argparse
import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from slide_explainer.config import MAX_CONCURRENCY, OUTPUT_DIR, ROUTER_IMAGE_MAX_EDGE
from slide_explainer.ingest.pdf_extractor import extract_pdf
from slide_explainer.llm.client import Content, LLMClient, SmallImage
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import RouteDecision, Slide

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).parent.parent / "prompts" / "router.md").read_text(encoding="utf-8")


def build_content(slide: Slide) -> Content:
    """The slide's text and one small image of its last page."""
    return [
        f"--- Slide {slide.index} ---\n{slide.raw_text}",
        SmallImage(Path(slide.image_path), ROUTER_IMAGE_MAX_EDGE),
    ]


def route_slide(client: LLMClient, slide: Slide) -> RouteDecision:
    decision = client.structured("router", PROMPT, build_content(slide), RouteDecision)
    return decision.model_copy(update={"slide_index": slide.index})


def uses_walkthrough(slide: Slide, route: RouteDecision) -> bool:
    """Code decides: an evolving figure is a worked example only if the slide is a diagram.
    (A code slide whose callouts appear one by one is also flagged by the extractor.)"""
    return slide.is_walkthrough and route.slide_type == "diagram"


def route_all(client: LLMClient, slides: list[Slide]) -> dict[int, RouteDecision]:
    """Label every slide in parallel, including slides flagged as walkthroughs."""

    def run(slide: Slide) -> RouteDecision:
        try:
            return route_slide(client, slide)
        except Exception as error:  # a failed label must not stop the pipeline
            log.error("router: slide %d failed (%s); using 'text'", slide.index, error)
            return RouteDecision(slide_index=slide.index, slide_type="text", confidence=0.0)

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        return {d.slide_index: d for d in pool.map(run, slides)}


def save_routes(routes: dict[int, RouteDecision], out_dir: Path) -> Path:
    """Write routes.json in slide order; return its path."""
    path = out_dir / "routes.json"
    data = [routes[i].model_dump() for i in sorted(routes)]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Router: label every slide's type")
    parser.add_argument("pdf", help="path to the PDF deck")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    slides = extract_pdf(args.pdf, out_dir)
    tracker = CostTracker()
    routes = route_all(LLMClient(tracker), slides)

    save_routes(routes, out_dir)
    tracker.save(out_dir / "route_cost.json")

    for slide in slides:
        d = routes[slide.index]
        note = ""
        if slide.is_walkthrough:
            note = (
                "  -> walkthrough" if uses_walkthrough(slide, d) else "  (flagged, not a diagram)"
            )
        print(f"{slide.index:>2}  {d.slide_type:<8} {d.confidence:.2f}{note}")
    counts = dict(sorted(Counter(d.slide_type for d in routes.values()).items()))
    print(f"{counts} | cost ${tracker.total_usd:.4f}")


if __name__ == "__main__":
    main()
