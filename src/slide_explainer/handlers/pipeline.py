"""S3 calls this when a PDF lands in uploads/: check the PDF, then run the pipeline.

The bucket's event notification (infra/) says: a new .pdf in uploads/ -> run this Lambda.
S3 does not wait for the answer, and may (rarely) report the same file twice.
"""

import logging
import os
import shutil
from urllib.parse import unquote_plus

import boto3

from slide_explainer.aws_stores import DynamoJobStore, S3ResultStore
from slide_explainer.cache import cache_key
from slide_explainer.config import JOBS_TABLE, OUTPUT_DIR
from slide_explainer.graph import run_pipeline
from slide_explainer.ingest.pdf_extractor import pdf_problem
from slide_explainer.runner import run_job

log = logging.getLogger(__name__)
NOT_THE_CHECKED_FILE = "The uploaded file is not the one that was checked. Please upload it again."


def handler(event, context):
    load_api_key()
    for record in event["Records"]:  # S3 can report several files at once
        key = unquote_plus(record["s3"]["object"]["key"])  # S3 sends the path %-encoded
        job_id = key.removeprefix("uploads/").removesuffix(".pdf")
        process(record["s3"]["bucket"]["name"], key, job_id)


def process(bucket: str, key: str, job_id: str, pipeline=run_pipeline) -> None:
    store = DynamoJobStore(JOBS_TABLE)
    job = store.load(job_id)
    if job is None or job.status != "processing" or job.stage != "uploaded":
        log.warning("ignoring %s: unknown job, or already handled", key)
        return
    folder = OUTPUT_DIR / job_id  # on Lambda OUTPUT_DIR is /tmp/outputs (env variable)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        pdf = folder / "input.pdf"
        boto3.client("s3").download_file(bucket, key, str(pdf))
        data = pdf.read_bytes()
        problem = pdf_problem(data)  # damaged, locked, too many pages: before any cost
        if problem is None and cache_key(data) != job.cache_key:
            problem = NOT_THE_CHECKED_FILE  # not the fingerprint sent to /upload-url
        if problem:
            job.status, job.error = "failed", problem
            store.save(job)
            return
        run_job(job, pdf, store, S3ResultStore(bucket), pipeline)
    finally:
        shutil.rmtree(folder, ignore_errors=True)  # a warm Lambda keeps /tmp: clean it


def load_api_key() -> None:
    """The Anthropic key lives in SSM Parameter Store (encrypted), never in the code or image.

    Fetched once: a warm Lambda keeps the environment variable for its next runs.
    """
    if os.environ.get("ANTHROPIC_API_KEY"):
        return
    name = os.environ["SLIDE_EXPLAINER_KEY_PARAM"]  # the parameter's name, set by infra/
    answer = boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)
    os.environ["ANTHROPIC_API_KEY"] = answer["Parameter"]["Value"]
