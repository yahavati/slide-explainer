"""Local web API for the Angular app (week 6). Run it with: uv run slide-api

Endpoints (production has the same ones, behind API Gateway + Lambda):
  POST /upload                       upload a PDF, start the pipeline in the background
                                     (or return the earlier job for the same PDF: no new cost)
  GET  /jobs/{job_id}                status, stage, progress and cost so far
  GET  /jobs/{job_id}/deck           everything the presentation needs, in one JSON
  GET  /jobs/{job_id}/export.md      the whole explained deck as one Markdown file (download)
  GET  /jobs/{job_id}/files/{path}   one output file, e.g. pages/page_001.png
Interactive docs (try every endpoint in the browser): http://localhost:8000/docs
"""

import json
import logging
import re
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response

from slide_explainer.cache import cache_key
from slide_explainer.config import OUTPUT_DIR
from slide_explainer.errors import RESTARTED, user_message
from slide_explainer.export import deck_markdown
from slide_explainer.graph import deck_warnings, run_pipeline, save_results
from slide_explainer.ingest.pdf_extractor import pdf_problem
from slide_explainer.jobs import JobStatus, JobStore, ProgressTracker
from slide_explainer.llm.client import LLMClient
from slide_explainer.schemas import DeckMap, QuizQuestion, SlideExplanation, Transition

log = logging.getLogger(__name__)

ANGULAR_DEV = "http://localhost:4200"  # the Angular dev server (ng serve)
JOB_ID = re.compile(r"^[0-9a-f]{32}$")  # uuid4().hex
NOT_IN_FILE_NAMES = re.compile(r'[\\/:*?"<>|\x00-\x1f]')  # not allowed in Windows file names


class UploadResult(JobStatus):
    cached: bool = False  # True: an earlier job for the same PDF, nothing new was run


def web_path(path: str) -> str:
    """A saved image path (a Windows disk path) -> a path the browser can ask for."""
    return "pages/" + path.replace("\\", "/").rsplit("/", 1)[-1]


def attachment(name: str) -> str:
    """A Content-Disposition header that makes the browser save the file as `name`.

    filename="..." must be plain ASCII, so a Hebrew name also goes in filename*=UTF-8''<%-codes>
    (RFC 6266); browsers prefer filename*, and older ones fall back to the plain name.
    """
    name = NOT_IN_FILE_NAMES.sub("_", name).strip()
    plain = name if name.isascii() else "deck.md"
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"


def create_app(root: Path, pipeline=run_pipeline) -> FastAPI:
    """root: where job folders go. pipeline: replaced by a fake in tests (no API cost)."""
    app = FastAPI(title="Slide Explainer")
    store = JobStore(root)
    for job_id in store.fail_unfinished(RESTARTED):  # nothing runs them after a restart
        log.warning("job %s was cut off by a server restart", job_id)
    # The browser blocks a page from calling a different address unless the server allows it.
    app.add_middleware(
        CORSMiddleware, allow_origins=[ANGULAR_DEV], allow_methods=["*"], allow_headers=["*"]
    )

    def job_folder(job_id: str) -> Path:
        if not JOB_ID.match(job_id) or store.load(job_id) is None:
            raise HTTPException(404, "No such job")
        return root / job_id

    def done_folder(job_id: str) -> Path:
        folder = job_folder(job_id)
        if store.load(job_id).status != "done":
            raise HTTPException(409, "The job is not done yet")
        return folder

    def read(folder: Path, name: str):
        return json.loads((folder / name).read_text(encoding="utf-8"))

    def run_job(job: JobStatus, pdf: Path) -> None:
        tracker = ProgressTracker(store, job)
        try:
            state = pipeline(pdf, pdf.parent, LLMClient(tracker), on_stage=tracker.set_stage)
            save_results(state, pdf.parent, tracker)
            job.status, job.stage = "done", "done"
            job.warnings = deck_warnings(state)
        except Exception as error:  # the page must learn about it, not wait forever
            log.exception("job %s failed", job.job_id)
            job.status, job.error = "failed", user_message(error)  # details are in the log
        tracker.update()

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
        store.save(job)  # creates the job folder
        pdf = root / job.job_id / "input.pdf"
        pdf.write_bytes(data)
        background.add_task(run_job, job, pdf)  # runs after this response is sent
        return UploadResult(**job.model_dump())

    @app.get("/jobs/{job_id}")
    def status(job_id: str) -> JobStatus:
        job_folder(job_id)  # 404 if unknown
        return store.load(job_id)

    @app.get("/jobs/{job_id}/deck")
    def deck(job_id: str) -> dict:
        folder = done_folder(job_id)
        slides = read(folder, "slides.json")
        for s in slides:
            s["image_path"] = web_path(s["image_path"])
            s["step_image_paths"] = [web_path(p) for p in s["step_image_paths"]]
        return {
            "deck_map": read(folder, "deck_map.json"),
            "slides": slides,
            "explanations": read(folder, "explanations.json"),
            "transitions": read(folder, "transitions.json"),
            "summary": (folder / "summary.md").read_text(encoding="utf-8"),
            "quiz": read(folder, "quiz.json"),
        }

    @app.get("/jobs/{job_id}/export.md")
    def export(job_id: str) -> Response:
        folder = done_folder(job_id)
        deck_map = DeckMap.model_validate(read(folder, "deck_map.json"))
        explanations = [
            SlideExplanation.model_validate(e) for e in read(folder, "explanations.json")
        ]
        transitions = [Transition.model_validate(t) for t in read(folder, "transitions.json")]
        text = deck_markdown(
            deck_map,
            {e.slide_index: e for e in explanations},
            {t.before_slide: t for t in transitions},
            len(read(folder, "slides.json")),
            (folder / "summary.md").read_text(encoding="utf-8"),
            [QuizQuestion.model_validate(q) for q in read(folder, "quiz.json")],
        )
        return Response(
            text,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": attachment(deck_map.deck_title + ".md")},
        )

    @app.get("/jobs/{job_id}/files/{path:path}")
    def file(job_id: str, path: str) -> FileResponse:
        folder = job_folder(job_id).resolve()
        target = (folder / path).resolve()
        # Without this check, "files/../../.env" could read the API key.
        if not target.is_relative_to(folder) or not target.is_file():
            raise HTTPException(404, "No such file")
        return FileResponse(target)

    return app


def main() -> None:
    import uvicorn  # the server program that runs the app

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(OUTPUT_DIR / "jobs"), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
