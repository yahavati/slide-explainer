import json
import threading
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Price:  # USD per 1M tokens
    input: float
    output: float
    cache_read: float

    @property
    def cache_write(self) -> float:
        return self.input * 1.25  # 5-minute cache write


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(input=4.00, output=20.00, cache_read=0.20),
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_read=0.20),
    # cache_read for Haiku 5.5 is assumed (10% of input); not confirmed in the price table
    "claude-haiku-5-5": Price(input=0.10, output=0.50, cache_read=0.01),
    # OpenAI embeddings (RAG): input only, no output tokens
    "text-embedding-3-small": Price(input=0.02, output=0.0, cache_read=0.0),
}
HAIKU_LONG_PROMPT = 100_000  # above this many prompt tokens, Haiku 5.5 uses the higher price
HAIKU_LONG_PRICE = Price(input=0.50, output=2.50, cache_read=0.05)


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int  # includes thinking tokens
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    @property
    def prompt_tokens(self) -> int:
        return self.input_tokens + self.cache_write_tokens + self.cache_read_tokens


def cost_usd(model: str, usage: Usage) -> float:
    if model not in PRICES:
        raise KeyError(f"No price for model {model!r}; add it to PRICES in llm/cost.py")
    price = PRICES[model]
    if model == "claude-haiku-5-5" and usage.prompt_tokens > HAIKU_LONG_PROMPT:
        price = HAIKU_LONG_PRICE
    return (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_write_tokens * price.cache_write
        + usage.cache_read_tokens * price.cache_read
    ) / 1_000_000


@dataclass(frozen=True)
class CallRecord:
    agent: str
    model: str
    usage: Usage
    cost_usd: float
    latency_s: float


class CostTracker:
    """Collects every LLM call of a run. Thread-safe: parallel agents add records concurrently."""

    def __init__(self) -> None:
        self.records: list[CallRecord] = []
        self._lock = threading.Lock()

    def add(self, record: CallRecord) -> None:
        with self._lock:
            self.records.append(record)

    @property
    def total_usd(self) -> float:
        return sum(r.cost_usd for r in self.records)

    def by_agent(self) -> dict[str, dict]:
        summary: dict[str, dict] = {}
        for r in self.records:
            s = summary.setdefault(
                r.agent, {"calls": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0}
            )
            s["calls"] += 1
            s["cost_usd"] += r.cost_usd
            s["input_tokens"] += r.usage.prompt_tokens
            s["output_tokens"] += r.usage.output_tokens
        return summary

    def save(self, path: str | Path) -> None:
        data = {
            "total_usd": self.total_usd,
            "by_agent": self.by_agent(),
            "calls": [asdict(r) for r in self.records],
        }
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")
