"""Cache key for a whole deck: the same PDF through the same pipeline gives the same result.

Why the whole deck and not each page: a slide's explanation depends on the deck map, on the
earlier slides it relies on (depends_on) and on its section, so the same page in another deck
would get a different explanation. A per-page cache would return wrong results.

The key = fingerprint (SHA-256) of the PDF bytes + fingerprint of the pipeline:
the prompt files, the model settings per agent, the image settings and CODE_VERSION.
Changing any of them gives a new key, so old results are not reused.
"""

import hashlib
from pathlib import Path

from slide_explainer import config
from slide_explainer.language import LANGUAGES, Language, language_rule

PROMPTS_DIR = Path(__file__).parent / "prompts"
# Raise this when a code change (not a prompt or model) changes the results, e.g. overlay merging.
CODE_VERSION = 1


def pipeline_version() -> str:
    """Fingerprint of everything besides the PDF that decides the results."""
    h = hashlib.sha256()
    for prompt in sorted(PROMPTS_DIR.glob("*.md")):
        h.update(prompt.name.encode())
        h.update(prompt.read_bytes())
    models = sorted(config.AGENT_MODELS.items())  # ModelConfig's repr lists all its fields
    settings = (
        models,
        config.DPI,
        config.IMAGE_MAX_EDGE,
        config.MAPPER_IMAGE_MAX_EDGE,
        config.ROUTER_IMAGE_MAX_EDGE,
        config.MAX_CRITIC_RETRIES,
        CODE_VERSION,
        [language_rule(lang) for lang in LANGUAGES],  # rewording a rule gives a new key
    )
    h.update(repr(settings).encode())
    return h.hexdigest()


def cache_key(pdf_bytes: bytes, language: Language = "auto") -> str:
    """The same PDF (byte for byte) + the same pipeline + the same language -> the same key."""
    return cache_key_from_hash(hashlib.sha256(pdf_bytes).hexdigest(), language)


def cache_key_from_hash(pdf_sha256: str, language: Language = "auto") -> str:
    """The same key when only the PDF's SHA-256 is known (AWS: the browser computes it,
    so the cache is checked before the upload). The same PDF in another language is
    another result, so the language is part of the key."""
    text = f"{pdf_sha256}:{pipeline_version()}:{language}"
    return hashlib.sha256(text.encode()).hexdigest()
