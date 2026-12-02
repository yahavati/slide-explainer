"""The light part of the upload flow: the cache check, the upload path, the upload guard.

No pipeline imports here (graph, agents, PyMuPDF): the upload_url Lambda imports this, and
Lambda gives a function only 10 seconds to start. runner.py holds the heavy part.
"""

import re
import uuid

from slide_explainer.cache import cache_key_from_hash
from slide_explainer.jobs import JobStatus, JobStore
from slide_explainer.language import Language

SHA256 = re.compile(r"^[0-9a-f]{64}$")  # a SHA-256 in hex: 64 characters


def upload_key(job_id: str) -> str:
    """Where the uploaded PDF goes (an S3 key); the job_id is read back from it."""
    return f"uploads/{job_id}.pdf"


def job_id_of(key: str) -> str:
    """uploads/<job_id>.pdf -> <job_id>"""
    return key.removeprefix("uploads/").removesuffix(".pdf")


def reuse_or_create(
    store: JobStore, sha256: str, language: Language = "auto"
) -> tuple[JobStatus, bool]:
    """The cache check: (the earlier job, True), or (a new job waiting for its upload, False)."""
    key = cache_key_from_hash(sha256, language)
    earlier = store.find_reusable(key)  # done, or still running (e.g. a double click)
    if earlier:
        return earlier, True
    job = JobStatus(job_id=uuid.uuid4().hex, status="processing", cache_key=key, language=language)
    store.save(job)
    return job, False


def waiting_for_upload(job: JobStatus | None) -> bool:
    """Only a new job takes a file, once: not an unknown, finished or running one."""
    return job is not None and job.status == "processing" and job.stage == "uploaded"
