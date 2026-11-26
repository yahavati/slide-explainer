"""Turn a technical error into a sentence a user can act on.

The page shows user_message(error); the full technical error still goes to the log.
"""

import anthropic

from slide_explainer.llm.client import LLMInvalidJSON, LLMRefusal, LLMTruncated

RESTARTED = "The server restarted while this deck was being explained. Please upload it again."


def user_message(error: Exception) -> str:
    # The SDK already retried these several times before we got here.
    if isinstance(error, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "The server's AI key is missing or invalid."
    if isinstance(
        error,
        (
            anthropic.RateLimitError,
            anthropic.OverloadedError,
            anthropic.ServiceUnavailableError,
            anthropic.InternalServerError,
        ),
    ):
        return "The AI service is busy. Please try again in a few minutes."
    if isinstance(error, (anthropic.APIConnectionError, anthropic.APITimeoutError)):
        return "The server could not reach the AI service. Please try again later."
    if isinstance(error, anthropic.BadRequestError) and "credit" in str(error).lower():
        return "The AI account is out of credit."
    if isinstance(error, (LLMRefusal, LLMTruncated, LLMInvalidJSON)):
        return "The AI could not finish this deck."
    return "Something went wrong while explaining this deck."
