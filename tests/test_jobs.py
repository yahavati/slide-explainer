import json
import threading

import pytest

from slide_explainer.jobs import DECK_FILES, FileJobStore, JobStatus, import_output


def write_output(folder, n_slides=3):
    folder.mkdir()
    for name in DECK_FILES:
        (folder / name).write_text("[]", encoding="utf-8")
    slides = [{"index": i} for i in range(1, n_slides + 1)]
    (folder / "slides.json").write_text(json.dumps(slides), encoding="utf-8")
    (folder / "pipeline_cost.json").write_text('{"total_usd": 1.25}', encoding="utf-8")


def test_import_output_makes_a_done_job(tmp_path):
    write_output(tmp_path / "deck")
    store = FileJobStore(tmp_path / "jobs")

    job = import_output(tmp_path / "deck", store)

    assert store.load(job.job_id) == job
    assert job.status == "done" and job.total == job.done == 3 and job.cost_usd == 1.25
    assert (tmp_path / "jobs" / job.job_id / "quiz.json").is_file()  # files copied


def test_import_output_refuses_an_incomplete_folder(tmp_path):
    write_output(tmp_path / "deck")
    (tmp_path / "deck" / "quiz.json").unlink()

    with pytest.raises(FileNotFoundError, match="quiz.json"):
        import_output(tmp_path / "deck", FileJobStore(tmp_path / "jobs"))


def test_loads_never_see_a_half_written_file_while_saving(tmp_path):
    store = FileJobStore(tmp_path)
    store.save(JobStatus(job_id="j", status="processing"))

    def keep_saving():
        for i in range(200):
            store.save(JobStatus(job_id="j", status="processing", done=i))

    writer = threading.Thread(target=keep_saving)
    writer.start()
    loads = [store.load("j") for _ in range(200)]  # raised "EOF while parsing" before the lock
    writer.join()
    assert all(job is not None and job.job_id == "j" for job in loads)
