"""Shared by the Lambda handlers."""

import json


def respond(status: int, body: dict) -> dict:
    """The answer format API Gateway expects from a Lambda: status code, headers, text body."""
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, ensure_ascii=False),
    }
