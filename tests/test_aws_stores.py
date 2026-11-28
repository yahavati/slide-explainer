"""The DynamoDB and S3 stores against moto, a fake AWS inside the test: no account, no cost."""

import time

import boto3

from slide_explainer.aws_stores import (
    TIMED_OUT,
    DynamoJobStore,
    S3ResultStore,
)
from slide_explainer.jobs import JobStatus
from slide_explainer.results import write_public_files
from tests.conftest import BUCKET, TABLE
from tests.test_results import write_outputs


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
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix="results/")["Contents"]
    keys = sorted(o["Key"] for o in listed)
    prefix = "results/" + "a" * 32 + "/"
    assert keys == [prefix + "deck.json", prefix + "export.md", prefix + "pages/page_001.png"]
    deck = s3.head_object(Bucket=BUCKET, Key=prefix + "deck.json")
    image = s3.head_object(Bucket=BUCKET, Key=prefix + "pages/page_001.png")
    export = s3.head_object(Bucket=BUCKET, Key=prefix + "export.md")
    assert deck["ContentType"] == "application/json" and image["ContentType"] == "image/png"
    assert export["ContentType"].startswith("text/markdown")
    assert export["ContentDisposition"].startswith('attachment; filename="deck.md"')  # Hebrew


def test_publish_keeps_the_other_outputs_private(aws, tmp_path):
    write_outputs(tmp_path)
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "page_001.png").write_bytes(b"png")
    (tmp_path / "input.pdf").write_bytes(b"%PDF")
    (tmp_path / "job.json").write_text("{}", encoding="utf-8")
    write_public_files(tmp_path)

    S3ResultStore(BUCKET).publish("a" * 32, tmp_path)

    s3 = boto3.client("s3")
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix="outputs/")["Contents"]
    names = {o["Key"].removeprefix("outputs/" + "a" * 32 + "/") for o in listed}
    assert "explanations.json" in names  # an intermediate file is kept
    assert not names & {"input.pdf", "job.json", "deck.json", "export.md"}  # kept elsewhere
    assert not any(name.startswith("pages") for name in names)  # images are in results/
    head = s3.head_object(Bucket=BUCKET, Key="outputs/" + "a" * 32 + "/explanations.json")
    assert head["ContentType"] == "application/json"
