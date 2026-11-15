"""The pipeline as a LangGraph graph: extract -> map -> route -> explain (parallel) -> summarize."""

import argparse
import time
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from slide_explainer.agents.explainers import explain_all, save_explanations
from slide_explainer.agents.mapper import load_or_map
from slide_explainer.agents.router import route_all, save_routes
from slide_explainer.agents.summarizer import summarize
from slide_explainer.config import OUTPUT_DIR
from slide_explainer.ingest.pdf_extractor import extract_pdf, save_slides
from slide_explainer.llm.client import LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.schemas import DeckState


def build_graph(client: LLMClient, out_dir: Path):
    """Connect the existing agents into a graph. Nodes see client and out_dir from here."""

    def extract_node(state: DeckState) -> dict:
        return {"slides": extract_pdf(state.pdf_path, out_dir)}

    def map_node(state: DeckState) -> dict:
        deck_map = load_or_map(client, state.slides, out_dir / "deck_map.json")
        return {"deck_map": deck_map, "cost_usd": client.tracker.total_usd}

    def route_node(state: DeckState) -> dict:
        return {"routes": route_all(client, state.slides), "cost_usd": client.tracker.total_usd}

    def explain_node(state: DeckState) -> dict:
        explanations = explain_all(client, state.slides, state.deck_map, state.routes)
        return {"explanations": explanations, "cost_usd": client.tracker.total_usd}

    def summarize_node(state: DeckState) -> dict:
        summary = summarize(client, state.deck_map, state.explanations)
        return {"summary": summary, "cost_usd": client.tracker.total_usd}

    graph = StateGraph(DeckState)
    graph.add_node("extract", extract_node)
    graph.add_node("map", map_node)
    graph.add_node("route", route_node)
    graph.add_node("explain", explain_node)
    graph.add_node("summarize", summarize_node)
    graph.add_edge(START, "extract")
    graph.add_edge("extract", "map")
    graph.add_edge("map", "route")
    graph.add_edge("route", "explain")
    graph.add_edge("explain", "summarize")
    graph.add_edge("summarize", END)
    return graph.compile()


def run_pipeline(pdf_path: str | Path, out_dir: Path, client: LLMClient) -> DeckState:
    result = build_graph(client, out_dir).invoke({"pdf_path": str(pdf_path)})
    return DeckState.model_validate(result)  # invoke returns a plain dict


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Full pipeline: extract, map, route, explain, summarize"
    )
    parser.add_argument("pdf", help="path to the PDF deck")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>)")
    args = parser.parse_args()
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / Path(args.pdf).stem

    tracker = CostTracker()
    start = time.perf_counter()
    state = run_pipeline(args.pdf, out_dir, LLMClient(tracker))
    seconds = time.perf_counter() - start

    save_slides(state.slides, out_dir)
    save_routes(state.routes, out_dir)
    md_path = save_explanations(state.explanations, out_dir)
    (out_dir / "summary.md").write_text(state.summary or "", encoding="utf-8")
    tracker.save(out_dir / "pipeline_cost.json")

    failed = sorted({s.index for s in state.slides} - set(state.explanations))
    status = f", failed: {failed}" if failed else ""
    print(f"{len(state.explanations)}/{len(state.slides)} slides explained{status}")
    print(f"cost ${state.cost_usd:.3f} | {seconds:.0f}s | -> {md_path.parent}")


if __name__ == "__main__":
    main()
