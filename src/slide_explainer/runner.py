"""Run one job: the same code for the local server (api.py) and the AWS Lambda (handlers/)."""

import logging
from pathlib import Path

from slide_explainer.errors import user_message
from slide_explainer.graph import deck_warnings, run_pipeline, save_results
from slide_explainer.jobs import JobStatus, JobStore, ProgressTracker
from slide_explainer.llm.client import LLMClient
from slide_explainer.results import ResultStore

log = logging.getLogger(__name__)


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
