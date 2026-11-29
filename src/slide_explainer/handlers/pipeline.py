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
from slide_explainer.config import JOBS_TABLE, OUTPUT_DIR
from slide_explainer.uploads import job_id_of, waiting_for_upload

log = logging.getLogger(__name__)


def handler(event, context):
    load_api_key()
    for record in event["Records"]:  # S3 can report several files at once
        key = unquote_plus(record["s3"]["object"]["key"])  # S3 sends the path %-encoded
        process(record["s3"]["bucket"]["name"], key, job_id_of(key))


def process(bucket: str, key: str, job_id: str, pipeline=None) -> None:
    # The pipeline (graph, agents, PyMuPDF) takes seconds to import: imported here, inside the
    # call (up to 15 minutes), not at start-up (Lambda allows 10 seconds).
    from slide_explainer.graph import run_pipeline
    from slide_explainer.runner import run_job, upload_problem

    store = DynamoJobStore(JOBS_TABLE)
    job = store.load(job_id)
    if not waiting_for_upload(job):
        log.warning("ignoring %s: unknown job, or already handled", key)
        return
    folder = OUTPUT_DIR / job_id  # on Lambda OUTPUT_DIR is /tmp/outputs (env variable)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        pdf = folder / "input.pdf"
        boto3.client("s3").download_file(bucket, key, str(pdf))
        problem = upload_problem(job, pdf.read_bytes())  # before any cost
        if problem:
            job.status, job.error = "failed", problem
            store.save(job)
            return
        run_job(job, pdf, store, S3ResultStore(bucket), pipeline or run_pipeline)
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
