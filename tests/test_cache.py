"""The deck cache key: PDF bytes + pipeline fingerprint."""

from slide_explainer import cache, config
from slide_explainer.language import LANGUAGES


def test_same_pdf_same_key_and_different_pdf_different_key():
    assert cache.cache_key(b"%PDF a") == cache.cache_key(b"%PDF a")
    assert cache.cache_key(b"%PDF a") != cache.cache_key(b"%PDF b")


def test_each_language_gets_its_own_key():
    assert cache.cache_key(b"%PDF a") == cache.cache_key(b"%PDF a", "auto")  # the default
    keys = {cache.cache_key(b"%PDF a", language) for language in LANGUAGES}
    assert len(keys) == len(LANGUAGES)


def test_prompt_change_changes_the_version(tmp_path, monkeypatch):
    (tmp_path / "explainer.md").write_text("Explain the slide.", encoding="utf-8")
    monkeypatch.setattr(cache, "PROMPTS_DIR", tmp_path)
    before = cache.pipeline_version()

    (tmp_path / "explainer.md").write_text("Explain the slide simply.", encoding="utf-8")

    assert cache.pipeline_version() != before


def test_model_change_changes_the_version(monkeypatch):
    before = cache.pipeline_version()
    models = dict(config.AGENT_MODELS, quiz=config.ModelConfig(config.CHEAP_MODEL))
    monkeypatch.setattr(config, "AGENT_MODELS", models)

    assert cache.pipeline_version() != before


def test_the_real_prompts_are_included():
    assert any(cache.PROMPTS_DIR.glob("explainer*.md"))  # the path is right
