"""Job status: one record per uploaded deck, so the web page can show progress.

Locally each job is a job.json file in the job's folder (JobStore). In production DynamoDB
will implement the same two methods (save, load), and api.py / the handlers stay the same.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from slide_explainer.llm.cost import CallRecord, CostTracker
from slide_explainer.schemas import DeckState


class JobStatus(BaseModel):
    job_id: str
    status: Literal["processing", "done", "failed"]
    stage: str = "uploaded"  # the stage running now: extract, map, explain, ... done
    done: int = 0  # slides explained so far (during explain)
    total: int = 0  # number of slides (known after extract)
    cost_usd: float = 0.0
    error: str | None = None


class JobStore:
    """One job.json per job folder under `root`."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, job: JobStatus) -> None:
        folder = self.root / job.job_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "job.json").write_text(job.model_dump_json(), encoding="utf-8")

    def load(self, job_id: str) -> JobStatus | None:
        path = self.root / job_id / "job.json"
        if not path.is_file():
            return None
        return JobStatus.model_validate_json(path.read_text(encoding="utf-8"))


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
