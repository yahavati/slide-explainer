"""The language of the text the student reads: the deck's own (auto), Hebrew or English.

Chosen per job. auto adds nothing: every writing prompt already says "write in the same
language as the slides". Any other choice adds one rule to the system prompt of every agent
that writes for the student (llm/client.py).
"""

from typing import Literal, get_args

Language = Literal["auto", "he", "en"]
LANGUAGES: tuple[str, ...] = get_args(Language)  # ("auto", "he", "en"): for the CLI and the API
NAMES = {"he": "Hebrew", "en": "English"}


def language_rule(language: Language) -> str:
    """The extra system-prompt rule for `language`; empty for auto."""
    if language == "auto":
        return ""
    name = NAMES[language]
    return (
        f"Language: write all text for the student in {name}, even if the slides are in "
        "another language. This overrides any other instruction about the language. "
        "Keep code, formulas, symbols and names exactly as on the slide. The first time a "
        "technical term appears, you may add its original form in parentheses after the "
        f"{name} word."
    )
