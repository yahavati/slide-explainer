"""Vector store: keeps one vector per chunk and finds the chunks closest to a question.

VectorStore is the interface the rest of the code uses. ChromaStore implements it locally
(on disk); in production an S3 Vectors store will implement the same two methods.
"""

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from slide_explainer.schemas import Chunk

COLLECTION = "slides"
CONCEPT_SEP = "; "  # Chroma metadata holds plain values only, so concepts are joined


class Hit(BaseModel):
    chunk: Chunk
    score: float  # cosine similarity: 1 = same direction (same meaning), 0 = unrelated


class VectorStore(Protocol):
    def replace_deck(self, deck: str, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        """Store a deck's chunks, replacing whatever that deck had before."""
        ...

    def query(
        self, vector: list[float], k: int, deck: str, section: str | None = None
    ) -> list[Hit]:
        """The k chunks of `deck` closest to `vector`, best first; optionally one section."""
        ...


def _to_metadata(chunk: Chunk) -> dict:
    return {
        "deck": chunk.deck,
        "slide_index": chunk.slide_index,
        "section": chunk.section,
        "role": chunk.role,
        "concepts": CONCEPT_SEP.join(chunk.concepts),
    }


def _from_metadata(chunk_id: str, text: str, meta: dict) -> Chunk:
    concepts = meta["concepts"].split(CONCEPT_SEP) if meta["concepts"] else []
    return Chunk(
        id=chunk_id,
        deck=meta["deck"],
        slide_index=meta["slide_index"],
        section=meta["section"],
        role=meta["role"],
        concepts=concepts,
        text=text,
    )


class ChromaStore:
    """Local store on disk (Chroma). One collection for all decks, filtered by deck."""

    def __init__(self, path: Path) -> None:
        import chromadb  # imported here: only code that really uses Chroma loads it

        client = chromadb.PersistentClient(path=str(path))
        # embedding_function=None: we always pass our own vectors, Chroma never embeds
        self._col = client.get_or_create_collection(
            COLLECTION, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
        )

    def replace_deck(self, deck: str, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")
        self._col.delete(where={"deck": deck})  # rerunning a deck replaces it: no duplicates
        if chunks:
            self._col.add(
                ids=[c.id for c in chunks],
                embeddings=vectors,
                documents=[c.text for c in chunks],
                metadatas=[_to_metadata(c) for c in chunks],
            )

    def query(
        self, vector: list[float], k: int, deck: str, section: str | None = None
    ) -> list[Hit]:
        where = (
            {"deck": deck} if section is None else {"$and": [{"deck": deck}, {"section": section}]}
        )
        r = self._col.query(
            query_embeddings=[vector],
            n_results=k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        rows = zip(
            r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0], strict=True
        )
        # Chroma returns cosine DISTANCE (0 = same); similarity is 1 - distance
        return [Hit(chunk=_from_metadata(i, t, m), score=1 - d) for i, t, m, d in rows]
