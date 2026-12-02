"""Unified LLM client: every agent calls LLMClient; the provider behind it can be swapped."""

import base64
import io
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

import anthropic
from PIL import Image
from pydantic import BaseModel, ValidationError

from slide_explainer.config import AGENT_MODELS, IMAGE_MAX_EDGE, STRUCTURED_RETRIES, ModelConfig
from slide_explainer.language import Language, language_rule
from slide_explainer.llm.cost import PRICES, CallRecord, CostTracker, Usage, cost_usd

log = logging.getLogger(__name__)

# Their output is never shown to the student: no language rule
NO_LANGUAGE_RULE = {"router", "critic"}


@dataclass(frozen=True)
class SmallImage:
    """An image to send downscaled (e.g. the mapper only needs an overview)."""

    path: Path
    max_edge: int


Content = list[str | Path | SmallImage]  # text parts and images, in order
T = TypeVar("T", bound=BaseModel)


class LLMRefusal(Exception):
    """The model declined to answer (safety classifier)."""


class LLMTruncated(Exception):
    """The answer hit max_tokens and was cut off."""


class LLMInvalidJSON(Exception):
    """The answer still failed validation after all retries."""


@dataclass
class LLMResponse:
    text: str
    model: str  # the model that actually answered (differs if a fallback ran)
    usage: Usage


class Provider(Protocol):
    def generate(self, cfg: ModelConfig, system: str, content: Content) -> LLMResponse: ...


class AnthropicProvider:
    # Models that accept server-side refusal fallbacks (fallbacks="default")
    FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}

    def __init__(self) -> None:
        # The SDK retries 408/409/429/5xx and connection errors with exponential backoff.
        self._client = anthropic.Anthropic(max_retries=4)

    def generate(self, cfg: ModelConfig, system: str, content: Content) -> LLMResponse:
        extra = {}
        if cfg.model in self.FALLBACK_MODELS:
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        if cfg.thinking:
            extra["thinking"] = {"type": "adaptive"}  # thinking blocks are dropped below
        blocks = [_to_block(part) for part in content]
        # Streaming avoids HTTP timeouts on long answers; we only need the final message.
        with self._client.beta.messages.stream(
            model=cfg.model,
            max_tokens=cfg.max_tokens,
            system=system,
            messages=[{"role": "user", "content": blocks}],
            output_config={"effort": cfg.effort},
            **extra,
        ) as stream:
            msg = stream.get_final_message()

        if msg.stop_reason == "refusal":
            raise LLMRefusal(f"{cfg.model} refused: {msg.stop_details}")
        if msg.stop_reason == "max_tokens":
            raise LLMTruncated(f"{cfg.model} hit max_tokens={cfg.max_tokens}")
        u = msg.usage
        usage = Usage(
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
            cache_read_tokens=u.cache_read_input_tokens or 0,
        )
        text = "".join(b.text for b in msg.content if b.type == "text")
        return LLMResponse(text, msg.model, usage)


def _to_block(part: str | Path | SmallImage) -> dict:
    if isinstance(part, SmallImage):
        return _image_block(part.path, part.max_edge)
    if isinstance(part, Path):
        return _image_block(part, IMAGE_MAX_EDGE)
    return {"type": "text", "text": part}


def _image_block(path: Path, max_edge: int) -> dict:
    img = Image.open(path)
    img.thumbnail((max_edge, max_edge))  # only shrinks, keeps the aspect ratio
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = base64.standard_b64encode(buf.getvalue()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}


class LLMClient:
    """The one entry point every agent uses: picks the model, calls it, records cost and latency."""

    def __init__(
        self, tracker: CostTracker, provider: Provider | None = None, language: Language = "auto"
    ) -> None:
        self.tracker = tracker
        self.provider = provider or AnthropicProvider()
        self.rule = language_rule(language)  # "" for auto

    def complete(self, agent: str, system: str, content: Content) -> str:
        cfg = AGENT_MODELS[agent]
        if self.rule and agent not in NO_LANGUAGE_RULE:
            system = f"{system}\n\n{self.rule}"
        start = time.perf_counter()
        resp = self.provider.generate(cfg, system, content)
        latency = time.perf_counter() - start
        priced_as = resp.model if resp.model in PRICES else cfg.model
        if priced_as != resp.model:
            log.warning("No price for %s; costing this call as %s", resp.model, cfg.model)
        cost = cost_usd(priced_as, resp.usage)
        self.tracker.add(CallRecord(agent, resp.model, resp.usage, cost, latency))
        return resp.text

    def structured(self, agent: str, system: str, content: Content, schema: type[T]) -> T:
        """Ask for JSON matching `schema`; on a validation error, re-ask with the error."""
        system = (
            f"{system}\n\nRespond with ONLY a JSON object matching this JSON Schema "
            f"(no prose, no code fences):\n{json.dumps(schema.model_json_schema())}"
        )
        for attempt in range(1, STRUCTURED_RETRIES + 2):
            text = self.complete(agent, system, content)
            try:
                return schema.model_validate_json(_extract_json(text))
            except ValidationError as error:
                log.warning("%s: invalid JSON (attempt %d): %s", agent, attempt, error)
                content = [
                    *content,
                    f"Your previous answer:\n{text}\n\nIt failed validation:\n{error}\n"
                    "Return the corrected JSON object only.",
                ]
        raise LLMInvalidJSON(
            f"{agent}: no valid {schema.__name__} after {STRUCTURED_RETRIES + 1} attempts"
        )


def _extract_json(text: str) -> str:
    """Take the JSON object out of an answer, even if it's wrapped in ``` fences or prose."""
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text
