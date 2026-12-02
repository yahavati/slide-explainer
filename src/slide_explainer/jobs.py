"""Job status: one record per uploaded deck, so the web page can show progress.

JobStore is the interface api.py and ProgressTracker use. Locally each job is a job.json
file in the job's folder (FileJobStore); in AWS DynamoJobStore (Part 1b) keeps the same
records in DynamoDB, and the code that calls save / load stays the same.
"""

import argparse
import json
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel

from slide_explainer.config import OUTPUT_DIR
from slide_explainer.language import Language
from slide_explainer.llm.cost import CallRecord, CostTracker
from slide_explainer.schemas import DeckState

JOB_ID = re.compile(r"^[0-9a-f]{32}$")  # uuid4().hex: anything else is not a job


class JobStatus(BaseModel):
    job_id: str
    status: Literal["processing", "done", "failed"]
    stage: str = "uploaded"  # the stage running now: extract, map, explain, ... done
    done: int = 0  # slides explained so far (during explain)
    total: int = 0  # number of slides (known after extract)
    cost_usd: float = 0.0
    error: str | None = None
    warnings: list[str] = []  # a done job with parts missing, e.g. a failed summary
    cache_key: str | None = None  # PDF + pipeline fingerprint (cache.py): finds a reusable job
    language: Language = "auto"  # the explanations' language, chosen at upload (language.py)


class JobStore(Protocol):
    """What a job store must do. Any class with these methods counts as a JobStore."""

    def save(self, job: JobStatus) -> None: ...

    def load(self, job_id: str) -> JobStatus | None: ...

    def fail_unfinished(self, message: str) -> list[str]:
        """Mark every "processing" job as failed (the server restarted); return their ids."""
        ...

    def find_reusable(self, cache_key: str) -> JobStatus | None:
        """A done or running job for the same deck (cache.py); never a failed one."""
        ...


class FileJobStore:
    """One job.json per job folder under `root` (local development)."""

    def __init__(self, root: Path) -> None:
        self.root = root
        # save and load never overlap: the pipeline thread writes while the browser's polling
        # reads, and write_text empties the file before writing, so a read could see "".
        self._lock = threading.Lock()

    def save(self, job: JobStatus) -> None:
        folder = self.root / job.job_id
        with self._lock:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "job.json").write_text(job.model_dump_json(), encoding="utf-8")

    def load(self, job_id: str) -> JobStatus | None:
        path = self.root / job_id / "job.json"
        with self._lock:
            if not path.is_file():
                return None
            return JobStatus.model_validate_json(path.read_text(encoding="utf-8"))

    def fail_unfinished(self, message: str) -> list[str]:
        """Mark every "processing" job as failed. Called when the server starts.

        A job runs inside the server process, so after a restart nothing is running it any
        more; left as "processing", its page would wait forever and the cache would keep
        returning it.
        """
        failed = []
        for path in sorted(self.root.glob("*/job.json")):
            job = self.load(path.parent.name)
            if job and job.status == "processing":
                job.status, job.error = "failed", message
                self.save(job)
                failed.append(job.job_id)
        return failed

    def find_reusable(self, cache_key: str) -> JobStatus | None:
        """A job for the same deck that is done or still running; a failed one is never reused.

        Locally: read every job.json (a few dozen at most). In DynamoDB: an index on cache_key.
        """
        for path in sorted(self.root.glob("*/job.json")):
            job = self.load(path.parent.name)
            if job and job.cache_key == cache_key and job.status != "failed":
                return job
        return None


class ProgressTracker(CostTracker):
    """A CostTracker that also saves the job after every LLM call: live cost and slide count."""

    def __init__(self, store: JobStore, job: JobStatus) -> None:
        super().__init__()
        self.store, self.job = store, job

    def set_stage(self, stage: str, state: DeckState) -> None:
        """Passed to run_pipeline as on_stage: called as each node starts."""
        self.job.stage = stage
        if state.slides:
            self.job.total = len(state.slides)
        self.update()

    def add(self, record: CallRecord) -> None:
        super().add(record)
        self.update()

    def update(self) -> None:
        with self._lock:  # explainers run in parallel: one save at a time
            # an estimate: a rare JSON re-ask counts twice, so it is capped at the slide count
            explained = sum(r.agent.startswith("explainer") for r in self.records)
            self.job.done = min(explained, self.job.total)
            self.job.cost_usd = self.total_usd
            self.store.save(self.job)


# Files the presentation reads (GET /jobs/{id}/deck)
DECK_FILES = (
    "slides.json",
    "deck_map.json",
    "explanations.json",
    "transitions.json",
    "summary.md",
    "quiz.json",
)


def import_output(src: Path, store: FileJobStore) -> JobStatus:
    """Copy a finished slide-run output folder in as a 'done' job: test the UI with no new run."""
    missing = [f for f in DECK_FILES if not (src / f).is_file()]
    if missing:
        raise FileNotFoundError(f"{src} is missing {', '.join(missing)}; run slide-run first")
    job_id = uuid.uuid4().hex
    shutil.copytree(src, store.root / job_id)
    slides = json.loads((src / "slides.json").read_text(encoding="utf-8"))
    cost_file = src / "pipeline_cost.json"
    cost = 0.0
    if cost_file.is_file():
        cost = json.loads(cost_file.read_text(encoding="utf-8"))["total_usd"]
    job = JobStatus(
        job_id=job_id,
        status="done",
        stage="done",
        done=len(slides),
        total=len(slides),
        cost_usd=cost,
    )
    store.save(job)
    return job


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Turn an existing slide-run output folder into a job, to open it in the UI"
    )
    parser.add_argument("folder", help="e.g. outputs/Planning_Delete-Relaxation")
    args = parser.parse_args()
    job = import_output(Path(args.folder), FileJobStore(OUTPUT_DIR / "jobs"))
    print(f"job {job.job_id}: {job.total} slides")
    print(f"open http://localhost:4200/deck/{job.job_id}")
