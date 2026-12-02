"""The pipeline as a LangGraph graph:
extract -> map -> route -> explain (parallel) -> critic <-> revise (retry loop)
-> transitions -> summarize -> quiz."""

import argparse
import logging
import time
from collections.abc import Callable
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from slide_explainer.agents.critic import review_all, save_review_history, save_reviews
from slide_explainer.agents.explainers import explain_all, save_explanations
from slide_explainer.agents.mapper import load_or_map
from slide_explainer.agents.quiz import save_quiz, write_quiz
from slide_explainer.agents.router import route_all, save_routes
from slide_explainer.agents.summarizer import summarize
from slide_explainer.agents.transitions import save_transitions, write_all
from slide_explainer.config import MAX_CRITIC_RETRIES, OUTPUT_DIR
from slide_explainer.export import lecture_markdown
from slide_explainer.ingest.pdf_extractor import extract_pdf, save_slides
from slide_explainer.language import LANGUAGES
from slide_explainer.llm.client import LLMClient
from slide_explainer.llm.cost import CostTracker
from slide_explainer.results import write_public_files
from slide_explainer.schemas import DeckState

log = logging.getLogger(__name__)


def slides_to_retry(state: DeckState) -> list[int]:
    """Rejected slides that still have rewrites left."""
    return [
        i
        for i, r in state.reviews.items()
        if not r.approved and state.retries.get(i, 0) < MAX_CRITIC_RETRIES
    ]


def after_critic(state: DeckState) -> str:
    """The conditional edge: back to the explainer, or on to the transitions."""
    return "revise" if slides_to_retry(state) else "transitions"


OnStage = Callable[[str, DeckState], None]  # (stage starting now, state so far)


def deck_warnings(state: DeckState) -> list[str]:
    """What is missing from a finished deck: failed slides first, then skipped parts."""
    missing = [s.index for s in state.slides if s.index not in state.explanations]
    warnings = []
    if missing:
        word = "slide has" if len(missing) == 1 else "slides have"
        listed = ", ".join(map(str, missing))
        warnings.append(f"{len(missing)} {word} no explanation (slide {listed}).")
    return warnings + state.warnings


def build_graph(client: LLMClient, out_dir: Path, on_stage: OnStage | None = None):
    """Connect the existing agents into a graph. Nodes see client and out_dir from here.

    on_stage (optional) is called as each node starts: the API uses it to show progress.
    """

    def step(name: str, node: Callable[[DeckState], dict]) -> Callable[[DeckState], dict]:
        def run(state: DeckState) -> dict:
            if on_stage:
                on_stage(name, state)
            return node(state)

        return run

    def extract_node(state: DeckState) -> dict:
        return {"slides": extract_pdf(state.pdf_path, out_dir)}

    def map_node(state: DeckState) -> dict:
        deck_map = load_or_map(client, state.slides, out_dir / "deck_map.json")
        return {"deck_map": deck_map, "cost_usd": client.tracker.total_usd}

    def route_node(state: DeckState) -> dict:
        return {"routes": route_all(client, state.slides), "cost_usd": client.tracker.total_usd}

    def explain_node(state: DeckState) -> dict:
        explanations = explain_all(client, state.slides, state.deck_map, state.routes)
        return {
            "explanations": explanations,
            "first_pass": explanations,  # revise never touches this: "the system without critic"
            "cost_usd": client.tracker.total_usd,
        }

    def critic_node(state: DeckState) -> dict:
        # A review always belongs to the current explanation: check the ones without a review.
        unchecked = {i: e for i, e in state.explanations.items() if i not in state.reviews}
        new = review_all(client, state.slides, state.deck_map, unchecked)
        return {
            "reviews": {**state.reviews, **new},
            "review_history": state.review_history + [new[i] for i in sorted(new)],
            "cost_usd": client.tracker.total_usd,
        }

    def revise_node(state: DeckState) -> dict:
        retry = slides_to_retry(state)
        feedback = {i: (state.explanations[i], state.reviews[i]) for i in retry}
        fixed = explain_all(client, state.slides, state.deck_map, state.routes, feedback)
        return {
            "explanations": {**state.explanations, **fixed},
            "reviews": {i: r for i, r in state.reviews.items() if i not in fixed},
            # Counted even if the rewrite failed, so the loop always ends.
            "retries": {**state.retries, **{i: state.retries.get(i, 0) + 1 for i in retry}},
            "cost_usd": client.tracker.total_usd,
        }

    # The late stages below are extras: if one fails, the deck is still shown without it,
    # instead of losing the explanations (~90% of the cost). The job lists it as a warning.
    def transitions_node(state: DeckState) -> dict:
        # Runs after the critic loop, so it bridges the final (approved or rewritten) explanations.
        try:
            transitions = write_all(client, state.deck_map, state.explanations, len(state.slides))
        except Exception as error:
            log.error("transitions failed: %s", error)
            return {
                "warnings": state.warnings
                + ["The transitions between slides could not be written."],
                "cost_usd": client.tracker.total_usd,
            }
        return {"transitions": transitions, "cost_usd": client.tracker.total_usd}

    def summarize_node(state: DeckState) -> dict:
        try:
            summary = summarize(client, state.deck_map, state.explanations)
        except Exception as error:
            log.error("summary failed: %s", error)
            return {
                "warnings": state.warnings + ["The summary could not be written."],
                "cost_usd": client.tracker.total_usd,
            }
        return {"summary": summary, "cost_usd": client.tracker.total_usd}

    def quiz_node(state: DeckState) -> dict:
        try:
            quiz = write_quiz(client, state.deck_map, state.explanations, state.summary or "")
        except Exception as error:  # a failed quiz must not lose the paid explanations
            log.error("quiz failed: %s", error)
            return {
                "warnings": state.warnings + ["The quiz could not be written."],
                "cost_usd": client.tracker.total_usd,
            }
        return {"quiz": quiz, "cost_usd": client.tracker.total_usd}

    graph = StateGraph(DeckState)
    graph.add_node("extract", step("extract", extract_node))
    graph.add_node("map", step("map", map_node))
    graph.add_node("route", step("route", route_node))
    graph.add_node("explain", step("explain", explain_node))
    graph.add_node("critic", step("critic", critic_node))
    graph.add_node("revise", step("revise", revise_node))
    graph.add_node("transitions", step("transitions", transitions_node))
    graph.add_node("summarize", step("summarize", summarize_node))
    graph.add_node("quiz", step("quiz", quiz_node))
    graph.add_edge(START, "extract")
    graph.add_edge("extract", "map")
    graph.add_edge("map", "route")
    graph.add_edge("route", "explain")
    graph.add_edge("explain", "critic")
    graph.add_conditional_edges("critic", after_critic, ["revise", "transitions"])
    graph.add_edge("revise", "critic")
    graph.add_edge("transitions", "summarize")
    graph.add_edge("summarize", "quiz")
    graph.add_edge("quiz", END)
    return graph.compile()


def run_pipeline(
    pdf_path: str | Path, out_dir: Path, client: LLMClient, on_stage: OnStage | None = None
) -> DeckState:
    result = build_graph(client, out_dir, on_stage).invoke({"pdf_path": str(pdf_path)})
    return DeckState.model_validate(result)  # invoke returns a plain dict


def save_results(state: DeckState, out_dir: Path, tracker: CostTracker) -> None:
    """Write every output file of a finished run (used by the CLI and the API)."""
    save_slides(state.slides, out_dir)
    save_routes(state.routes, out_dir)
    save_reviews(state.reviews, out_dir)
    save_review_history(state.review_history, out_dir)
    save_explanations(state.explanations, out_dir)
    save_explanations(state.first_pass, out_dir, name="explanations_first_pass")
    save_transitions(state.transitions, out_dir)
    n_slides = len(state.slides)
    lecture = lecture_markdown(state.deck_map, state.explanations, state.transitions, n_slides)
    (out_dir / "lecture.md").write_text(lecture, encoding="utf-8")
    (out_dir / "summary.md").write_text(state.summary or "", encoding="utf-8")
    save_quiz(state.quiz, out_dir)  # quiz.json + quiz.md
    tracker.save(out_dir / "pipeline_cost.json")
    write_public_files(out_dir)  # deck.json + export.md: what the browser reads


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Full pipeline: extract, map, route, explain, critic, transitions, "
        "summarize, quiz"
    )
    parser.add_argument("pdf", help="path to the PDF deck")
    parser.add_argument("--out", help="output folder (default: outputs/<pdf name>[_<language>])")
    parser.add_argument(
        "--language",
        choices=LANGUAGES,
        default="auto",
        help="language of the explanations: auto (the deck's own), he or en",
    )
    args = parser.parse_args()
    # A folder per language: the mapper reuses a deck_map.json it finds in the folder, so a
    # Hebrew run next to an English one would take the English section titles.
    suffix = "" if args.language == "auto" else f"_{args.language}"
    out_dir = Path(args.out) if args.out else OUTPUT_DIR / (Path(args.pdf).stem + suffix)

    tracker = CostTracker()
    start = time.perf_counter()
    state = run_pipeline(args.pdf, out_dir, LLMClient(tracker, language=args.language))
    seconds = time.perf_counter() - start
    save_results(state, out_dir, tracker)
    n_slides = len(state.slides)

    failed = sorted({s.index for s in state.slides} - set(state.explanations))
    status = f", failed: {failed}" if failed else ""
    print(f"{len(state.explanations)}/{len(state.slides)} slides explained{status}")
    approved = sum(r.approved for r in state.reviews.values())
    rejected = sorted(i for i, r in state.reviews.items() if not r.approved)
    print(
        f"critic: {approved}/{len(state.reviews)} approved | retried: {state.retries}"
        f" | still rejected: {rejected}"
    )
    print(
        f"transitions: {len(state.transitions)}/{n_slides + 1}"
    )  # intro + one per slide 2..n + outro
    print(f"quiz: {len(state.quiz)} questions")
    print(f"cost ${state.cost_usd:.3f} | {seconds:.0f}s | -> {out_dir}")


if __name__ == "__main__":
    main()
