"""POST /upload-url with {"sha256": "<the PDF's fingerprint>", "language": "auto|he|en"}:
the cache check (per language), then a permit.

The PDF itself never passes through here (API Gateway takes at most 10 MB): the browser sends
only the fingerprint. A known PDF gets its earlier job back (cached, no upload, no cost); a new
one gets a job and a presigned POST: a 5-minute permit to upload exactly this file to S3.
"""

import json

import boto3

from slide_explainer.aws_stores import DynamoJobStore
from slide_explainer.config import DATA_BUCKET, JOBS_TABLE, MAX_UPLOAD_MB
from slide_explainer.handlers.common import respond
from slide_explainer.language import LANGUAGES
from slide_explainer.uploads import SHA256, reuse_or_create, upload_key

PERMIT_SECONDS = 300  # the upload must start within 5 minutes


def handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")
        sha256, language = body.get("sha256", ""), body.get("language", "auto")
    except (json.JSONDecodeError, AttributeError):
        sha256, language = "", "auto"
    if not isinstance(sha256, str) or not SHA256.match(sha256):
        return respond(400, {"detail": "Missing or invalid sha256"})
    if language not in LANGUAGES:
        return respond(400, {"detail": "Unknown language"})
    job, cached = reuse_or_create(DynamoJobStore(JOBS_TABLE), sha256, language)
    if cached:
        return respond(200, {**job.model_dump(), "cached": True, "upload": None})
    # Built and signed here, with no call to S3. S3 checks it when the file arrives.
    upload = boto3.client("s3").generate_presigned_post(
        DATA_BUCKET,
        upload_key(job.job_id),  # only this exact path
        Fields={"Content-Type": "application/pdf"},
        Conditions=[
            {"Content-Type": "application/pdf"},  # declared as a PDF (pdf_problem checks it)
            ["content-length-range", 1, MAX_UPLOAD_MB * 1024 * 1024],  # 1 byte to 50 MB
        ],
        ExpiresIn=PERMIT_SECONDS,
    )
    return respond(200, {**job.model_dump(), "cached": False, "upload": upload})
