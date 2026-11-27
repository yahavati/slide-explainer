"""GET /jobs/{job_id}: the job card (status, stage, progress, cost). The upload page polls it."""

from slide_explainer.aws_stores import DynamoJobStore
from slide_explainer.config import JOBS_TABLE
from slide_explainer.handlers.common import respond
from slide_explainer.jobs import JOB_ID


def handler(event, context):
    job_id = event["pathParameters"]["job_id"]  # API Gateway fills it from the path
    job = DynamoJobStore(JOBS_TABLE).load(job_id) if JOB_ID.match(job_id) else None
    if job is None:
        return respond(404, {"detail": "No such job"})
    return respond(200, job.model_dump())
