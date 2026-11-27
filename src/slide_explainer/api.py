"""Local web API for the Angular app (week 6). Run it with: uv run slide-api

Endpoints (production has the same ones, behind API Gateway + Lambda):
  POST /upload                       upload a PDF, start the pipeline in the background
                                     (or return the earlier job for the same PDF: no new cost)
  GET  /jobs/{job_id}                status, stage, progress and cost so far
  GET  /results/{job_id}/{path}      a finished job's files (results.py): deck.json,
                                     export.md, pages/*.png. In AWS the browser reads
                                     them from S3 + CloudFront instead.
Interactive docs (try every endpoint in the browser): http://localhost:8000/docs
"""

import logging
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from slide_explainer.cache import cache_key
from slide_explainer.config import OUTPUT_DIR
from slide_explainer.errors import RESTARTED
from slide_explainer.graph import run_pipeline
from slide_explainer.ingest.pdf_extractor import pdf_problem
from slide_explainer.jobs import JOB_ID, FileJobStore, JobStatus, JobStore
from slide_explainer.results import (
    LocalResultStore,
    ResultStore,
    attachment,
    export_title,
    is_public,
    write_public_files,
)
from slide_explainer.runner import run_job

log = logging.getLogger(__name__)

ANGULAR_DEV = "http://localhost:4200"  # the Angular dev server (ng serve)


class UploadResult(JobStatus):
    cached: bool = False  # True: an earlier job for the same PDF, nothing new was run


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

    @app.post("/upload")
    def upload(file: UploadFile, background: BackgroundTasks) -> UploadResult:
        if not (file.filename or "").lower().endswith(".pdf"):
            raise HTTPException(400, "Please upload a PDF file")
        data = file.file.read()
        problem = pdf_problem(data)  # before any cost: empty, not a PDF, too big, locked
        if problem:
            raise HTTPException(400, problem)
        key = cache_key(data)
        earlier = store.find_reusable(key)  # done, or still running (e.g. a double click)
        if earlier:
            log.info("upload matches job %s: reusing it", earlier.job_id)
            return UploadResult(**earlier.model_dump(), cached=True)
        job = JobStatus(job_id=uuid.uuid4().hex, status="processing", cache_key=key)
        store.save(job)
        pdf = root / job.job_id / "input.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)  # any JobStore, not only the file one
        pdf.write_bytes(data)
        background.add_task(run_job, job, pdf, store, results, pipeline)  # after the response
        return UploadResult(**job.model_dump())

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
