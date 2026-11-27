"""One job from upload to results: the same code for the local server (api.py) and AWS (handlers/).

The upload has two requests, locally and in AWS:
  1. /upload-url with the PDF's SHA-256: reuse_or_create (the cache check)
  2. the file itself to the permit's address (S3, or the local stand-in): upload_problem,
     then run_job
"""

import logging
import re
import uuid
from pathlib import Path

from slide_explainer.cache import cache_key, cache_key_from_hash
from slide_explainer.errors import user_message
from slide_explainer.graph import deck_warnings, run_pipeline, save_results
from slide_explainer.ingest.pdf_extractor import pdf_problem
from slide_explainer.jobs import JobStatus, JobStore, ProgressTracker
from slide_explainer.llm.client import LLMClient
from slide_explainer.results import ResultStore

log = logging.getLogger(__name__)

SHA256 = re.compile(r"^[0-9a-f]{64}$")  # a SHA-256 in hex: 64 characters
NOT_THE_CHECKED_FILE = "The uploaded file is not the one that was checked. Please upload it again."


def upload_key(job_id: str) -> str:
    """Where the uploaded PDF goes (an S3 key); the job_id is read back from it."""
    return f"uploads/{job_id}.pdf"


def job_id_of(key: str) -> str:
    """uploads/<job_id>.pdf -> <job_id>"""
    return key.removeprefix("uploads/").removesuffix(".pdf")


def reuse_or_create(store: JobStore, sha256: str) -> tuple[JobStatus, bool]:
    """The cache check: (the earlier job, True), or (a new job waiting for its upload, False)."""
    key = cache_key_from_hash(sha256)
    earlier = store.find_reusable(key)  # done, or still running (e.g. a double click)
    if earlier:
        return earlier, True
    job = JobStatus(job_id=uuid.uuid4().hex, status="processing", cache_key=key)
    store.save(job)
    return job, False


def waiting_for_upload(job: JobStatus | None) -> bool:
    """Only a new job takes a file, once: not an unknown, finished or running one."""
    return job is not None and job.status == "processing" and job.stage == "uploaded"


def upload_problem(job: JobStatus, data: bytes) -> str | None:
    """What is wrong with the uploaded file, before any cost: damaged, locked, too big,
    or not the file whose fingerprint was checked (which would poison the cache)."""
    problem = pdf_problem(data)
    if problem is None and cache_key(data) != job.cache_key:
        problem = NOT_THE_CHECKED_FILE
    return problem


def run_job(
    job: JobStatus, pdf: Path, store: JobStore, results: ResultStore, pipeline=run_pipeline
) -> None:
    """Run the pipeline on `pdf`, save and publish the results, record done or failed.

    The outputs go next to the PDF. pipeline: replaced by a fake in tests (no API cost).
    """
    tracker = ProgressTracker(store, job)  # saves live progress and cost to the store
    try:
        state = pipeline(pdf, pdf.parent, LLMClient(tracker), on_stage=tracker.set_stage)
        save_results(state, pdf.parent, tracker)
        results.publish(job.job_id, pdf.parent)  # the browser can read the files now
        job.status, job.stage = "done", "done"
        job.warnings = deck_warnings(state)
    except Exception as error:  # the page must learn about it, not wait forever
        log.exception("job %s failed", job.job_id)
        job.status, job.error = "failed", user_message(error)  # details are in the log
    tracker.update()
