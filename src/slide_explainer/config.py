import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # reads .env (API key, overrides) into environment variables

STRONG_MODEL = "claude-opus-5-5"  # vision + reasoning: $4 / $20 per 1M tokens (in / out)
CHEAP_MODEL = "claude-haiku-5-5"  # simple, high-volume jobs: $0.10 / $0.50 per 1M tokens
# eval only: neither the explainer (Opus) nor the critic (Haiku), so it does not grade itself
JUDGE_MODEL = "claude-sonnet-5-5"  # $2 / $10 per 1M tokens


@dataclass(frozen=True)
class ModelConfig:
    model: str
    effort: str = "medium"  # thinking depth: low | medium | high | xhigh | max
    max_tokens: int = 16000  # hard cap on output length (thinking counts toward it)
    thinking: bool = False  # adaptive thinking: a hidden scratchpad before the answer


AGENT_MODELS: dict[str, ModelConfig] = {
    # Week 1
    "baseline": ModelConfig(
        os.getenv("SLIDE_EXPLAINER_BASELINE_MODEL", STRONG_MODEL), max_tokens=64000
    ),
    # Later weeks: strong model where understanding the slide matters
    "mapper": ModelConfig(STRONG_MODEL, effort="high"),
    "explainer": ModelConfig(STRONG_MODEL),  # general (slide-explain, no router)
    "explainer_title": ModelConfig(STRONG_MODEL, effort="low", max_tokens=4000),
    "explainer_text": ModelConfig(STRONG_MODEL),
    "explainer_diagram": ModelConfig(STRONG_MODEL),
    "explainer_formula_code": ModelConfig(STRONG_MODEL),
    "explainer_walkthrough": ModelConfig(STRONG_MODEL),
    "summarizer": ModelConfig(STRONG_MODEL),
    "quiz": ModelConfig(STRONG_MODEL),
    "qa": ModelConfig(STRONG_MODEL),
    # Cheap model for simple, repeated jobs
    "router": ModelConfig(CHEAP_MODEL, effort="low", max_tokens=1024),
    "critic": ModelConfig(CHEAP_MODEL, effort="low", max_tokens=4000),
    # Evaluation (eval/): judges, not part of the product
    "judge_coverage": ModelConfig(CHEAP_MODEL, effort="low", max_tokens=2000),
    # thinking: without a scratchpad, the judge listed claims and then retracted them in place
    "judge_faithfulness": ModelConfig(JUDGE_MODEL, max_tokens=16000, thinking=True),
    # thinking: without a scratchpad, Haiku drafted and word-counted inside the transition text
    # one call writes a whole section's transitions (up to ~8), so a higher output cap
    "transition": ModelConfig(CHEAP_MODEL, effort="low", max_tokens=8000, thinking=True),
}

OUTPUT_DIR = Path(os.getenv("SLIDE_EXPLAINER_OUTPUT_DIR", "outputs"))
DPI = int(os.getenv("SLIDE_EXPLAINER_DPI", "150"))
IMAGE_MAX_EDGE = 1568  # px; images are downscaled only when sent to the LLM
MAPPER_IMAGE_MAX_EDGE = 768  # px; the mapper needs an overview, not details
ROUTER_IMAGE_MAX_EDGE = 768  # px; enough to tell a diagram from a formula
MAX_CONCURRENCY = 8  # parallel LLM calls (week 2+)
STRUCTURED_RETRIES = 2  # re-asks when the JSON answer fails validation
MAX_CRITIC_RETRIES = 2  # rewrites per slide after a rejection (CLAUDE.md)
