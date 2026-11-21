from slide_explainer.config import EMBEDDING_MODEL
from slide_explainer.llm.cost import CostTracker
from slide_explainer.llm.embeddings import Embedder
from slide_explainer.rag.store import ChromaStore
from slide_explainer.schemas import Chunk


class FakeEmbeddings:
    """Records each request; the vector of text 'tN' is [N, 1]."""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def embed(self, model, texts):
        assert model == EMBEDDING_MODEL
        self.batches.append(texts)
        return [[float(t[1:]), 1.0] for t in texts], 10 * len(texts)


def chunk(deck: str, i: int, section: str = "S1", concepts: list[str] | None = None) -> Chunk:
    return Chunk(
        id=f"{deck}:{i}",
        deck=deck,
        slide_index=i,
        section=section,
        role="definition",
        concepts=concepts or [],
        text=f"slide {i} of {deck}",
    )


def test_embedder_batches_keeps_order_and_records_cost():
    provider, tracker = FakeEmbeddings(), CostTracker()
    texts = [f"t{n}" for n in range(250)]

    vectors = Embedder(tracker, provider).embed(texts)

    assert [len(b) for b in provider.batches] == [100, 100, 50]  # EMBED_BATCH = 100
    assert vectors[0] == [0.0, 1.0] and vectors[249] == [249.0, 1.0]
    assert [r.agent for r in tracker.records] == ["embed"] * 3
    assert tracker.total_usd == 2500 * 0.02 / 1_000_000  # 10 tokens per text, $0.02 / 1M


def test_query_returns_closest_first_with_metadata(tmp_path):
    store = ChromaStore(tmp_path)
    chunks = [chunk("d", 1, concepts=["hmax", "hadd"]), chunk("d", 2)]
    store.replace_deck("d", chunks, [[1.0, 0.0], [0.0, 1.0]])

    hits = store.query([0.9, 0.1], k=2, deck="d")

    assert [h.chunk.slide_index for h in hits] == [1, 2]
    assert hits[0].chunk == chunks[0]  # concepts list survives the round trip
    assert hits[0].score > 0.9 > hits[1].score


def test_section_filter(tmp_path):
    store = ChromaStore(tmp_path)
    chunks = [chunk("d", 1, "Intro"), chunk("d", 2, "Heuristics"), chunk("d", 3, "Heuristics")]
    store.replace_deck("d", chunks, [[1.0, 0.0], [0.0, 1.0], [0.1, 1.0]])

    hits = store.query([1.0, 0.0], k=5, deck="d", section="Heuristics")

    assert sorted(h.chunk.slide_index for h in hits) == [2, 3]


def test_replace_deck_keeps_other_decks(tmp_path):
    store = ChromaStore(tmp_path)
    store.replace_deck("a", [chunk("a", 1), chunk("a", 2)], [[1.0, 0.0], [0.0, 1.0]])
    store.replace_deck("b", [chunk("b", 1)], [[1.0, 0.0]])

    store.replace_deck("a", [chunk("a", 7)], [[1.0, 0.0]])  # rerun deck a

    assert [h.chunk.id for h in store.query([1.0, 0.0], k=5, deck="a")] == ["a:7"]
    assert [h.chunk.id for h in store.query([1.0, 0.0], k=5, deck="b")] == ["b:1"]
