"""Embeddings: text -> a vector of numbers. Texts with similar meaning get nearby vectors.

Like llm/client.py: one class talks to the provider (OpenAI), the rest of the code only
sees Embedder, and every request is recorded in the cost tracker.
"""

import time
from typing import Protocol

from slide_explainer.config import EMBED_BATCH, EMBEDDING_MODEL
from slide_explainer.llm.cost import CallRecord, CostTracker, Usage, cost_usd


class EmbeddingProvider(Protocol):
    def embed(self, model: str, texts: list[str]) -> tuple[list[list[float]], int]:
        """Return (one vector per text, in order; tokens used)."""
        ...


class OpenAIEmbeddings:
    def __init__(self) -> None:
        from openai import OpenAI  # imported here: tests use a fake provider, no key needed

        self._client = OpenAI(max_retries=4)  # reads OPENAI_API_KEY from the environment (.env)

    def embed(self, model: str, texts: list[str]) -> tuple[list[list[float]], int]:
        resp = self._client.embeddings.create(model=model, input=texts)
        return [d.embedding for d in resp.data], resp.usage.total_tokens


class Embedder:
    """Texts -> vectors, in batches; each request recorded in the cost tracker as 'embed'."""

    def __init__(self, tracker: CostTracker, provider: EmbeddingProvider | None = None) -> None:
        self.tracker = tracker
        self.provider = provider or OpenAIEmbeddings()

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH):
            batch = texts[start : start + EMBED_BATCH]
            t0 = time.perf_counter()
            batch_vectors, tokens = self.provider.embed(EMBEDDING_MODEL, batch)
            usage = Usage(input_tokens=tokens, output_tokens=0)
            cost = cost_usd(EMBEDDING_MODEL, usage)
            latency = time.perf_counter() - t0
            self.tracker.add(CallRecord("embed", EMBEDDING_MODEL, usage, cost, latency))
            vectors += batch_vectors
        return vectors
