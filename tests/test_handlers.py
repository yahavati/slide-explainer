"""The Lambda handlers against moto (a fake AWS) and a fake pipeline: no AWS, no LLM, no cost.

The tests build the events API Gateway and S3 would send, and call handler(event, None).
"""

import hashlib
import json
import os
import subprocess
import sys

import boto3
import pytest

from slide_explainer import runner
from slide_explainer.aws_stores import DynamoJobStore
from slide_explainer.handlers import pipeline, status, upload_url
from slide_explainer.jobs import JobStatus
from slide_explainer.results import write_public_files
from tests.conftest import BUCKET, TABLE
from tests.test_api import fake_pipeline, fake_save, make_pdf

PDF = make_pdf()


@pytest.fixture
def lambdas(aws, monkeypatch, tmp_path, languages):
    """The handlers as on Lambda: our bucket, /tmp is tmp_path, a fake LLM client."""
    monkeypatch.setattr(upload_url, "DATA_BUCKET", BUCKET)
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", tmp_path)

    def save(state, out_dir, tracker):
        fake_save(state, out_dir, tracker)
        write_public_files(out_dir)  # what the real save_results does at the end

    monkeypatch.setattr(runner, "save_results", save)


def ask_upload(sha256, **more) -> tuple[int, dict]:
    """POST /upload-url, as API Gateway passes it to the Lambda (more: e.g. language="he")."""
    answer = upload_url.handler({"body": json.dumps({"sha256": sha256, **more})}, None)
    return answer["statusCode"], json.loads(answer["body"])


def s3_event(key: str) -> dict:
    """What S3 sends when a file is saved (only the fields the handler reads)."""
    return {"Records": [{"s3": {"bucket": {"name": BUCKET}, "object": {"key": key}}}]}


def upload_and_run(
    data: bytes, fingerprint_of: bytes = PDF, run=fake_pipeline, language: str = "auto"
) -> JobStatus:
    """The whole AWS flow: /upload-url, the browser's upload to S3, S3 calling the pipeline."""
    _, job = ask_upload(hashlib.sha256(fingerprint_of).hexdigest(), language=language)
    key = job["upload"]["fields"]["key"]
    boto3.client("s3").put_object(Bucket=BUCKET, Key=key, Body=data)  # the browser's upload
    pipeline.process(BUCKET, key, job["job_id"], run)  # what handler() calls for this event
    return DynamoJobStore(TABLE).load(job["job_id"])


def test_status_returns_the_job_card(lambdas):
    DynamoJobStore(TABLE).save(JobStatus(job_id="a" * 32, status="processing", done=2))

    found = status.handler({"pathParameters": {"job_id": "a" * 32}}, None)
    unknown = status.handler({"pathParameters": {"job_id": "b" * 32}}, None)
    bad = status.handler({"pathParameters": {"job_id": "../x"}}, None)

    assert found["statusCode"] == 200 and json.loads(found["body"])["done"] == 2
    assert unknown["statusCode"] == 404 and bad["statusCode"] == 404


@pytest.mark.parametrize("sha256", ["", "abc", "Z" * 64, 123])
def test_upload_url_refuses_a_bad_fingerprint(lambdas, sha256):
    assert ask_upload(sha256)[0] == 400


@pytest.mark.parametrize("language", ["fr", "", None, 5, ["he"]])
def test_upload_url_refuses_an_unknown_language(lambdas, language):
    code, answer = ask_upload("1" * 64, language=language)
    assert code == 400 and answer["detail"] == "Unknown language"


def test_the_chosen_language_reaches_dynamodb_and_the_pipeline(lambdas, languages):
    job = upload_and_run(PDF, language="he")

    assert job.status == "done" and job.language == "he"  # read back from DynamoDB
    assert languages == ["he"]  # run_job made the LLM client with it
    sha256 = hashlib.sha256(PDF).hexdigest()
    assert ask_upload(sha256, language="he")[1]["cached"] is True
    assert ask_upload(sha256)[1]["cached"] is False  # auto: another result, not this one


def test_upload_url_gives_a_new_pdf_a_job_and_a_permit(lambdas):
    code, answer = ask_upload("1" * 64)

    assert code == 200 and answer["cached"] is False
    assert answer["upload"]["fields"]["key"] == f"uploads/{answer['job_id']}.pdf"
    assert "policy" in answer["upload"]["fields"]  # the signed rules S3 checks
    assert DynamoJobStore(TABLE).load(answer["job_id"]).stage == "uploaded"


def test_a_known_pdf_needs_no_upload(lambdas):
    first = upload_and_run(PDF)

    code, again = ask_upload(hashlib.sha256(PDF).hexdigest())

    assert first.status == "done"
    assert code == 200 and again["cached"] is True and again["job_id"] == first.job_id
    assert again["upload"] is None  # nothing to upload, nothing to pay


def test_an_upload_runs_the_pipeline_and_publishes(lambdas, tmp_path):
    job = upload_and_run(PDF)

    assert job.status == "done" and job.cost_usd == 0.5
    s3 = boto3.client("s3")
    deck = s3.get_object(Bucket=BUCKET, Key=f"results/{job.job_id}/deck.json")
    assert json.loads(deck["Body"].read())["summary"] == "sum"
    assert not (tmp_path / job.job_id).exists()  # /tmp cleaned for the next run


def test_a_different_file_than_the_fingerprint_fails(lambdas):
    runs = []
    job = upload_and_run(make_pdf(text="other"), run=lambda *a, **k: runs.append(1))

    assert job.status == "failed" and job.error == runner.NOT_THE_CHECKED_FILE
    assert runs == []  # failed before any cost


def test_a_broken_pdf_fails_before_any_cost(lambdas):
    runs = []
    data = b"%PDF-1.4 broken"
    job = upload_and_run(data, fingerprint_of=data, run=lambda *a, **k: runs.append(1))

    assert job.status == "failed" and "damaged" in job.error
    assert runs == []


def test_a_second_report_of_the_same_file_is_ignored(lambdas):
    runs = []

    def counting(pdf, out_dir, client, on_stage):
        runs.append(1)
        return fake_pipeline(pdf, out_dir, client, on_stage)

    job = upload_and_run(PDF, run=counting)
    pipeline.process(BUCKET, f"uploads/{job.job_id}.pdf", job.job_id, counting)  # again
    pipeline.process(BUCKET, "uploads/" + "f" * 32 + ".pdf", "f" * 32, counting)  # unknown

    assert runs == [1]  # ran once: the deck is paid for once


def test_handler_reads_the_s3_event(lambdas, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")  # so load_api_key does not ask SSM
    seen = []
    monkeypatch.setattr(pipeline, "process", lambda *args: seen.append(args))

    pipeline.handler(s3_event("uploads/" + "a" * 32 + ".pdf"), None)

    assert seen == [(BUCKET, "uploads/" + "a" * 32 + ".pdf", "a" * 32)]


def test_the_api_key_comes_from_parameter_store(aws, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("SLIDE_EXPLAINER_KEY_PARAM", "/slide-explainer/anthropic-key")
    boto3.client("ssm").put_parameter(
        Name="/slide-explainer/anthropic-key", Value="fake-key", Type="SecureString"
    )

    pipeline.load_api_key()

    assert os.environ["ANTHROPIC_API_KEY"] == "fake-key"


def test_handlers_start_without_the_pipeline():
    """Lambda gives a function 10 seconds to start; the pipeline (PyMuPDF...) takes longer to
    import on a small Lambda. So no handler may import it at the top: a fresh Python checks."""
    code = (
        "import sys; "
        "import slide_explainer.handlers.pipeline, slide_explainer.handlers.status; "
        "import slide_explainer.handlers.upload_url; "
        "print(sorted({'pymupdf', 'slide_explainer.graph'} & set(sys.modules)))"
    )
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "[]"
