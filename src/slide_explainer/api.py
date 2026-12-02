"""Local web API for the Angular app (week 6). Run it with: uv run slide-api

Endpoints (production has the same ones, behind API Gateway + Lambda):
  POST /upload-url                   {"sha256", "language"}: the earlier job for the same PDF
                                     and language (no new cost),
                                     or a new job + where to send the file
  POST /upload-file                  the file (form: key + file); in AWS the browser sends it
                                     to S3 instead, and S3 starts the pipeline Lambda
  GET  /jobs/{job_id}                status, stage, progress and cost so far
  GET  /results/{job_id}/{path}      a finished job's files (results.py): deck.json,
                                     export.md, pages/*.png. In AWS the browser reads
                                     them from S3 + CloudFront instead.
Interactive docs (try every endpoint in the browser): http://localhost:8000/docs
"""

import logging
from pathlib import Path
from typing import Annotated

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from slide_explainer.config import OUTPUT_DIR
from slide_explainer.errors import RESTARTED
from slide_explainer.graph import run_pipeline
from slide_explainer.jobs import JOB_ID, FileJobStore, JobStatus, JobStore
from slide_explainer.language import LANGUAGES
from slide_explainer.results import (
    LocalResultStore,
    ResultStore,
    attachment,
    export_title,
    is_public,
    write_public_files,
)
from slide_explainer.runner import run_job, upload_problem
from slide_explainer.uploads import (
    SHA256,
    job_id_of,
    reuse_or_create,
    upload_key,
    waiting_for_upload,
)

log = logging.getLogger(__name__)

ANGULAR_DEV = "http://localhost:4200"  # the Angular dev server (ng serve)


class UploadRequest(BaseModel):
    sha256: str  # the PDF's fingerprint, computed in the browser
    language: str = "auto"  # checked below, as the Lambda does (400, not FastAPI's 422)


class UploadPermit(BaseModel):
    """Where and how to send the file: in AWS a presigned POST to S3, locally /upload-file."""

    url: str
    fields: dict[str, str]  # form fields sent before the file


class UploadResult(JobStatus):
    cached: bool = False  # True: an earlier job for the same PDF, nothing new was run
    upload: UploadPermit | None = None  # a new PDF: where to send the file


def create_app(
    root: Path,
    pipeline=run_pipeline,
    store: JobStore | None = None,
    results: ResultStore | None = None,
) -> FastAPI:
    """root: where job folders go. pipeline: replaced by a fake in tests (no API cost).

    store / results: where job records and finished files go; local files by default.
    """
    app = FastAPI(title="Slide Explainer")
    store = store or FileJobStore(root)
    results = results or LocalResultStore()
    for job_id in store.fail_unfinished(RESTARTED):  # nothing runs them after a restart
        log.warning("job %s was cut off by a server restart", job_id)
    # The browser blocks a page from calling a different address unless the server allows it.
    app.add_middleware(
        CORSMiddleware, allow_origins=[ANGULAR_DEV], allow_methods=["*"], allow_headers=["*"]
    )

    def known_job(job_id: str) -> JobStatus:
        job = store.load(job_id) if JOB_ID.match(job_id) else None
        if job is None:
            raise HTTPException(404, "No such job")
        return job

    @app.post("/upload-url")
    def upload_url(body: UploadRequest, request: Request) -> UploadResult:
        """Like the Lambda: the cache check, then a 'permit' for the local stand-in for S3."""
        if not SHA256.match(body.sha256):
            raise HTTPException(400, "Missing or invalid sha256")
        if body.language not in LANGUAGES:
            raise HTTPException(400, "Unknown language")
        job, cached = reuse_or_create(store, body.sha256, body.language)
        if cached:
            log.info("upload matches job %s: reusing it", job.job_id)
            return UploadResult(**job.model_dump(), cached=True)
        permit = UploadPermit(
            url=str(request.base_url) + "upload-file",  # http://localhost:8000/upload-file
            fields={"key": upload_key(job.job_id)},  # uploads/<id>.pdf, as in S3
        )
        return UploadResult(**job.model_dump(), upload=permit)

    @app.post("/upload-file", status_code=204)
    def upload_file(
        background: BackgroundTasks, key: Annotated[str, Form()], file: UploadFile
    ) -> None:
        """Locally plays S3 + the pipeline Lambda: receive the file, check it, start the run.

        Like S3, it accepts any file for a valid permit; a bad PDF becomes a failed job
        with the reason, which the upload page shows.
        """
        job_id = job_id_of(key)
        job = store.load(job_id) if JOB_ID.match(job_id) else None
        if not waiting_for_upload(job):
            raise HTTPException(403, "This upload is not allowed")  # as S3 refuses a bad permit
        data = file.file.read()
        pdf = root / job_id / "input.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)  # any JobStore, not only the file one
        pdf.write_bytes(data)
        problem = upload_problem(job, data)  # before any cost
        if problem:
            job.status, job.error = "failed", problem
            store.save(job)
            return
        job.stage = "queued"  # takes no second file (waiting_for_upload) while it starts
        store.save(job)
        background.add_task(run_job, job, pdf, store, results, pipeline)  # after the response

    @app.get("/jobs/{job_id}")
    def status(job_id: str) -> JobStatus:
        return known_job(job_id)  # 404 if unknown

    @app.get("/results/{job_id}/{path:path}")
    def result_file(job_id: str, path: str) -> FileResponse:
        """The same files the browser reads from S3 + CloudFront in AWS."""
        job = known_job(job_id)
        if not is_public(path):  # input.pdf and job.json stay private, as in S3
            raise HTTPException(404, "No such file")
        if job.status != "done":
            raise HTTPException(409, "The job is not done yet")
        folder = (root / job_id).resolve()
        if not (folder / "deck.json").is_file():
            write_public_files(folder)  # a job that finished before deck.json existed
        target = (folder / path).resolve()
        # Without this check, "pages/../../.env" could read the API key.
        if not target.is_relative_to(folder) or not target.is_file():
            raise HTTPException(404, "No such file")
        if path == "export.md":  # make the browser save it, named after the deck
            disposition = attachment(export_title(folder))
            return FileResponse(
                target,
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": disposition},
            )
        return FileResponse(target)

    return app


def main() -> None:
    import uvicorn  # the server program that runs the app

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(OUTPUT_DIR / "jobs"), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
