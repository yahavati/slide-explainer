"""Friendly messages for the errors a job can end with."""

import anthropic
import httpx
import pytest

from slide_explainer.errors import user_message
from slide_explainer.llm.client import LLMTruncated


def api_error(cls, status: int, message: str = "error"):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(message, response=httpx.Response(status, request=request), body=None)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (api_error(anthropic.AuthenticationError, 401), "AI key is missing or invalid"),
        (api_error(anthropic.RateLimitError, 429), "busy"),
        (api_error(anthropic.InternalServerError, 500), "busy"),
        (
            api_error(anthropic.BadRequestError, 400, "Your credit balance is too low"),
            "out of credit",
        ),
        (LLMTruncated("hit max_tokens"), "could not finish"),
        (RuntimeError("xref table broken"), "Something went wrong"),
    ],
)
def test_user_message(error, expected):
    assert expected in user_message(error)


def test_connection_error():
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    assert "could not reach" in user_message(anthropic.APIConnectionError(request=request))
