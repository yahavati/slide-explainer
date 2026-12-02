"""Shared test setup. pytest loads this file by itself, before the tests."""

from types import SimpleNamespace

import boto3
import pytest
from moto import mock_aws

from slide_explainer import runner
from slide_explainer.aws_stores import CACHE_INDEX
from slide_explainer.config import JOBS_TABLE

TABLE, BUCKET = JOBS_TABLE, "slide-explainer-test"


@pytest.fixture
def languages(monkeypatch) -> list[str]:
    """A fake LLMClient for run_job (no model, no cost); the list of languages it was made with."""
    made: list[str] = []

    def fake_client(tracker, language="auto"):
        made.append(language)
        return SimpleNamespace(tracker=tracker)

    monkeypatch.setattr(runner, "LLMClient", fake_client)
    return made


@pytest.fixture
def aws(monkeypatch):
    """A fake AWS (moto) with the table and bucket the app expects; infra/ creates the real ones.

    Every boto3 call inside the test goes to moto: no account, no network, no cost.
    """
    for name in ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]:
        monkeypatch.setenv(name, "testing")  # fake keys: nothing can reach real AWS
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName=TABLE,
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "job_id", "AttributeType": "S"},
                {"AttributeName": "cache_key", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": CACHE_INDEX,
                    "KeySchema": [{"AttributeName": "cache_key", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",  # on-demand: pay per read/write, nothing when idle
        )
        boto3.client("s3").create_bucket(Bucket=BUCKET)
        yield
