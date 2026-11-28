"""The AWS versions of the stores (week 7): job records in DynamoDB, results in S3.

The same interfaces as jobs.JobStore and results.ResultStore, so api.py, ProgressTracker and
the Lambda handlers do not care which one they get. Tested with moto (a fake AWS): no account,
no cost.
"""

import time
from pathlib import Path

import boto3

from slide_explainer.jobs import JobStatus
from slide_explainer.results import PUBLIC_FILES, attachment, export_title

# Lambda stops a run after 15 minutes without telling anyone. A job still "processing" after
# 16 minutes was cut off: count it as failed, so its page stops waiting and the cache skips it.
STALE_SECONDS = 16 * 60
TIMED_OUT = "The run took too long and was stopped. Please upload the deck again."
CACHE_INDEX = "by_cache_key"  # the GSI (a second index): find a job by its cache_key


class DynamoJobStore:
    """One DynamoDB item per job: job_id (the key), cache_key (indexed), updated_at, data."""

    def __init__(self, table: str, client=None) -> None:
        self.table = table
        self.db = client or boto3.client("dynamodb")

    def save(self, job: JobStatus) -> None:
        item = {
            "job_id": {"S": job.job_id},  # "S": DynamoDB's type letter for text
            "data": {"S": job.model_dump_json()},  # the whole card as JSON text
            "updated_at": {"N": str(int(time.time()))},  # "N": a number (sent as text)
        }
        if job.cache_key:  # an item without cache_key is simply not in the index
            item["cache_key"] = {"S": job.cache_key}
        self.db.put_item(TableName=self.table, Item=item)  # creates or replaces the item

    def load(self, job_id: str) -> JobStatus | None:
        answer = self.db.get_item(
            TableName=self.table,
            Key={"job_id": {"S": job_id}},
            ConsistentRead=True,  # the newest save, so the progress bar never jumps back
        )
        return self._job(answer["Item"]) if "Item" in answer else None

    def fail_unfinished(self, message: str) -> list[str]:
        """Nothing to do: Lambda has no server restart. A run cut off by the 15-minute
        limit is caught by the stale rule in _job instead."""
        return []

    def find_reusable(self, cache_key: str) -> JobStatus | None:
        answer = self.db.query(
            TableName=self.table,
            IndexName=CACHE_INDEX,
            KeyConditionExpression="cache_key = :k",
            ExpressionAttributeValues={":k": {"S": cache_key}},
        )
        for item in answer["Items"]:
            job = self._job(item)
            if job.status != "failed":
                return job
        return None

    @staticmethod
    def _job(item: dict) -> JobStatus:
        job = JobStatus.model_validate_json(item["data"]["S"])
        age = time.time() - int(item["updated_at"]["N"])
        if job.status == "processing" and age > STALE_SECONDS:
            job.status, job.error = "failed", TIMED_OUT
        return job


CONTENT_TYPES = {
    ".json": "application/json",
    ".md": "text/markdown; charset=utf-8",
    ".png": "image/png",
}


# not copied to outputs/: kept elsewhere already (uploads/, DynamoDB, results/)
NOT_KEPT = {"input.pdf", "job.json", *PUBLIC_FILES}


class S3ResultStore:
    """Uploads a finished job's public files to s3://<bucket>/results/<job_id>/...
    and the other pipeline outputs to the private outputs/<job_id>/ (never served)."""

    def __init__(
        self,
        bucket: str,
        client=None,
        prefix: str = "results/",
        private_prefix: str = "outputs/",
    ) -> None:
        self.bucket, self.prefix, self.private_prefix = bucket, prefix, private_prefix
        self.s3 = client or boto3.client("s3")

    def publish(self, job_id: str, folder: Path) -> None:
        files = [folder / name for name in PUBLIC_FILES]
        files += sorted((folder / "pages").glob("*.png"))
        for path in files:
            extra = {"ContentType": CONTENT_TYPES[path.suffix]}
            if path.name == "export.md":  # the browser saves it, named after the deck
                extra["ContentDisposition"] = attachment(export_title(folder))
            key = self.prefix + job_id + "/" + path.relative_to(folder).as_posix()
            self.s3.upload_file(str(path), self.bucket, key, ExtraArgs=extra)
        self._keep_private(job_id, folder)

    def _keep_private(self, job_id: str, folder: Path) -> None:
        """Reviews, routes, first pass, costs...: Lambda deletes /tmp after the run, so
        without this they are lost. Kept for debugging and the eval, never shown on the web."""
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.name not in NOT_KEPT:
                kind = CONTENT_TYPES.get(path.suffix, "application/octet-stream")
                key = self.private_prefix + job_id + "/" + path.name
                self.s3.upload_file(str(path), self.bucket, key, ExtraArgs={"ContentType": kind})
