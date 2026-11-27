"""The DynamoDB and S3 stores against moto, a fake AWS inside the test: no account, no cost."""

import time

import boto3
import pytest
from moto import mock_aws

from slide_explainer.aws_stores import (
    CACHE_INDEX,
    TIMED_OUT,
    DynamoJobStore,
    S3ResultStore,
)
from slide_explainer.jobs import JobStatus
from slide_explainer.results import write_public_files
from tests.test_results import write_outputs

TABLE, BUCKET = "jobs", "slide-explainer-test"


@pytest.fixture
def aws(monkeypatch):
    """A fake AWS with the table and bucket the app expects (infra/ will create the real ones)."""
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


def job(job_id="a" * 32, status="processing", key="k1", **more) -> JobStatus:
    return JobStatus(job_id=job_id, status=status, cache_key=key, **more)


def test_save_then_load(aws):
    store = DynamoJobStore(TABLE)
    saved = job(done=3, total=10, cost_usd=0.42, warnings=["w"])

    store.save(saved)

    assert store.load(saved.job_id) == saved
    assert store.load("b" * 32) is None


def test_find_reusable_skips_failed_and_other_decks(aws):
    store = DynamoJobStore(TABLE)
    store.save(job("a" * 32, "failed"))
    store.save(job("b" * 32, "done"))
    store.save(job("c" * 32, "done", key="other"))

    assert store.find_reusable("k1").job_id == "b" * 32
    assert store.find_reusable("missing") is None


def test_a_run_cut_off_by_the_lambda_limit_counts_as_failed(aws, monkeypatch):
    store = DynamoJobStore(TABLE)
    with monkeypatch.context() as m:  # saved 17 minutes ago
        m.setattr(time, "time", lambda: 1_000_000)
        store.save(job())
    monkeypatch.setattr(time, "time", lambda: 1_000_000 + 17 * 60)

    loaded = store.load("a" * 32)

    assert loaded.status == "failed" and loaded.error == TIMED_OUT
    assert store.find_reusable("k1") is None  # the cache runs it again


def test_a_recent_run_is_still_processing(aws):
    store = DynamoJobStore(TABLE)
    store.save(job())
    assert store.load("a" * 32).status == "processing"


def test_publish_uploads_only_the_public_files(aws, tmp_path):
    write_outputs(tmp_path)
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "page_001.png").write_bytes(b"png")
    (tmp_path / "input.pdf").write_bytes(b"%PDF")
    write_public_files(tmp_path)

    S3ResultStore(BUCKET).publish("a" * 32, tmp_path)

    s3 = boto3.client("s3")
    keys = sorted(o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"])
    prefix = "results/" + "a" * 32 + "/"
    assert keys == [prefix + "deck.json", prefix + "export.md", prefix + "pages/page_001.png"]
    deck = s3.head_object(Bucket=BUCKET, Key=prefix + "deck.json")
    image = s3.head_object(Bucket=BUCKET, Key=prefix + "pages/page_001.png")
    export = s3.head_object(Bucket=BUCKET, Key=prefix + "export.md")
    assert deck["ContentType"] == "application/json" and image["ContentType"] == "image/png"
    assert export["ContentType"].startswith("text/markdown")
    assert export["ContentDisposition"].startswith('attachment; filename="deck.md"')  # Hebrew
