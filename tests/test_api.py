"""The local API with a fake pipeline: no PDF processing, no LLM calls, no cost."""

import hashlib
import json

import pymupdf
import pytest
from fastapi.testclient import TestClient

from slide_explainer import api, runner
from slide_explainer.llm.cost import CallRecord, Usage
from slide_explainer.schemas import DeckState, Slide


def make_pdf(pages: int = 1, text: str = "hi", password: str | None = None) -> bytes:
    """A real (tiny) PDF: uploads are opened with PyMuPDF before the pipeline runs."""
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page().insert_text((72, 72), text)
    if password:
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password)
    return doc.tobytes()


PDF = ("deck.pdf", make_pdf(), "application/pdf")
TITLE = "Search: A*"  # the export turns ":" into "_" in the file name


def fake_pipeline(pdf, out_dir, client, on_stage):
    slide = Slide(index=1, image_path=str(out_dir / "pages" / "page_001.png"), raw_text="hi")
    state = DeckState(pdf_path=str(pdf), slides=[slide])
    on_stage("extract", DeckState(pdf_path=str(pdf)))
    on_stage("explain", state)
    client.tracker.add(CallRecord("explainer_text", "m", Usage(10, 10), 0.5, 0.1))
    return state


def fake_save(state, out_dir, tracker):
    (out_dir / "pages").mkdir()
    (out_dir / "pages" / "page_001.png").write_bytes(b"png")
    slides = [s.model_dump() for s in state.slides]
    deck_map = {
        "deck_title": TITLE,
        "main_topic": "t",
        "audience_level": "intro",
        "sections": [],
        "key_concepts": [],
        "slide_roles": {},
        "depends_on": {},
    }
    explanation = {
        "slide_index": 1,
        "title": "Hi",
        "explanation": "Hello.",
        "key_points": [],
        "terms": {},
    }
    question = {
        "question": "Q?",
        "options": ["a", "b", "c", "d"],
        "answer_index": 1,
        "source_slides": [1],
    }
    for name, data in {
        "slides.json": slides,
        "deck_map.json": deck_map,
        "explanations.json": [explanation],
        "transitions.json": [],
        "quiz.json": [question],
    }.items():
        (out_dir / name).write_text(json.dumps(data), encoding="utf-8")
    (out_dir / "summary.md").write_text("sum", encoding="utf-8")


def upload(client: TestClient, data: bytes = PDF[1], language: str = "auto") -> dict:
    """The browser's two requests: /upload-url with the fingerprint, then the file if new."""
    body = {"sha256": hashlib.sha256(data).hexdigest(), "language": language}
    job = client.post("/upload-url", json=body).json()
    if job["upload"]:
        files = {"file": ("deck.pdf", data, "application/pdf")}
        sent = client.post(job["upload"]["url"], data=job["upload"]["fields"], files=files)
        assert sent.status_code == 204  # like S3: stored, nothing to say
    return job


@pytest.fixture
def make_client(tmp_path, monkeypatch, languages):
    monkeypatch.setattr(runner, "save_results", fake_save)

    def make(pipeline=fake_pipeline):
        return TestClient(api.create_app(tmp_path, pipeline))

    return make


def test_upload_runs_job_to_done(make_client):
    client = make_client()

    job = upload(client)
    # TestClient runs background tasks before returning, so the job is already finished
    status = client.get(f"/jobs/{job['job_id']}").json()

    assert job["status"] == "processing"
    assert status["status"] == "done" and status["stage"] == "done"
    assert status["done"] == 1 and status["total"] == 1 and status["cost_usd"] == 0.5


@pytest.mark.parametrize("sha256", ["", "abc", "Z" * 64])
def test_upload_url_refuses_a_bad_fingerprint(make_client, sha256):
    r = make_client().post("/upload-url", json={"sha256": sha256})
    assert r.status_code == 400


def test_the_chosen_language_reaches_the_job_and_the_pipeline(make_client, languages):
    client = make_client()

    job_id = upload(client, language="he")["job_id"]

    assert client.get(f"/jobs/{job_id}").json()["language"] == "he"
    assert languages == ["he"]  # run_job made the LLM client with it


def test_each_language_has_its_own_cache(make_client, languages):
    client = make_client()

    auto = upload(client)
    hebrew = upload(client, language="he")  # the same PDF, another language: a new run
    again = upload(client, language="he")  # the same PDF and language: the cached run

    assert hebrew["cached"] is False and hebrew["job_id"] != auto["job_id"]
    assert again["cached"] is True and again["job_id"] == hebrew["job_id"]
    assert languages == ["auto", "he"]  # two runs, not three


@pytest.mark.parametrize("language", ["fr", "", "HE"])
def test_upload_url_refuses_an_unknown_language(make_client, language):
    r = make_client().post("/upload-url", json={"sha256": "1" * 64, "language": language})
    assert r.status_code == 400 and r.json()["detail"] == "Unknown language"


def test_a_new_pdf_gets_a_permit(make_client):
    job = make_client().post("/upload-url", json={"sha256": "1" * 64}).json()

    assert job["cached"] is False and job["stage"] == "uploaded"
    assert job["upload"]["url"].endswith("/upload-file")
    assert job["upload"]["fields"] == {"key": f"uploads/{job['job_id']}.pdf"}


def test_upload_file_takes_only_a_file_for_a_waiting_job(make_client):
    client = make_client()
    job = upload(client)  # done: its file was already taken
    files = {"file": ("deck.pdf", PDF[1], "application/pdf")}

    for key in [f"uploads/{job['job_id']}.pdf", "uploads/" + "0" * 32 + ".pdf", "../x"]:
        r = client.post("/upload-file", data={"key": key}, files=files)
        assert r.status_code == 403  # like S3 refusing a bad permit


def test_a_different_file_than_the_fingerprint_fails(make_client):
    runs = []
    client = make_client(lambda *args, **kw: runs.append(1))
    job = client.post("/upload-url", json={"sha256": hashlib.sha256(PDF[1]).hexdigest()}).json()

    files = {"file": ("deck.pdf", make_pdf(text="other"), "application/pdf")}
    client.post("/upload-file", data=job["upload"]["fields"], files=files)
    status = client.get(f"/jobs/{job['job_id']}").json()

    assert status["status"] == "failed" and "not the one that was checked" in status["error"]
    assert runs == []  # failed before any cost


def test_unknown_job_is_404(make_client):
    client = make_client()
    assert client.get("/jobs/" + "0" * 32).status_code == 404
    assert client.get("/jobs/not-an-id").status_code == 404


def test_failed_pipeline_reports_error(make_client):
    def broken(pdf, out_dir, client, on_stage):
        raise RuntimeError("model is down")

    client = make_client(broken)
    job_id = upload(client)["job_id"]

    status = client.get(f"/jobs/{job_id}").json()
    assert status["status"] == "failed"
    assert status["error"] == "Something went wrong while explaining this deck."  # no raw text
    assert client.get(f"/results/{job_id}/deck.json").status_code == 409  # nothing to show


def test_deck_gives_browser_paths_and_files_are_served(make_client):
    client = make_client()
    job_id = upload(client)["job_id"]

    deck = client.get(f"/results/{job_id}/deck.json").json()
    image = deck["slides"][0]["image_path"]

    assert image == "pages/page_001.png" and deck["summary"] == "sum"
    assert client.get(f"/results/{job_id}/{image}").content == b"png"


def test_files_cannot_leave_the_job_folder(make_client, tmp_path):
    (tmp_path / "secret.env").write_text("KEY", encoding="utf-8")
    client = make_client()
    job_id = upload(client)["job_id"]

    assert client.get(f"/results/{job_id}/pages/..%2F..%2Fsecret.env").status_code == 404
    assert client.get(f"/results/{job_id}/pages/missing.png").status_code == 404


def test_only_public_files_are_served(make_client):
    client = make_client()
    job_id = upload(client)["job_id"]

    # private, as in S3: only deck.json, export.md and pages/ are published
    for name in ["input.pdf", "job.json", "slides.json"]:
        assert client.get(f"/results/{job_id}/{name}").status_code == 404


def test_uses_the_given_stores(tmp_path, monkeypatch, languages):
    from slide_explainer.jobs import FileJobStore

    monkeypatch.setattr(runner, "save_results", fake_save)
    published = []
    store = FileJobStore(tmp_path / "records")

    class Results:
        def publish(self, job_id, folder):
            published.append((job_id, folder))

    client = TestClient(api.create_app(tmp_path, fake_pipeline, store, Results()))
    job_id = upload(client)["job_id"]

    assert store.load(job_id).status == "done"  # the records went to the given store
    assert published == [(job_id, tmp_path / job_id)]  # published once, when done


def test_same_pdf_twice_runs_once(make_client):
    runs = []

    def counting(pdf, out_dir, client, on_stage):
        runs.append(pdf)
        return fake_pipeline(pdf, out_dir, client, on_stage)

    client = make_client(counting)
    first = upload(client)
    second = upload(client)

    assert len(runs) == 1  # no second pipeline run, so no new cost
    assert first["cached"] is False
    assert second["cached"] is True and second["job_id"] == first["job_id"]
    assert second["status"] == "done" and second["cost_usd"] == 0.5  # the first run's cost


def test_different_pdf_runs_again(make_client):
    client = make_client()
    first = upload(client)
    other = upload(client, make_pdf(text="other"))

    assert other["cached"] is False and other["job_id"] != first["job_id"]


def test_changed_pipeline_runs_again(make_client, monkeypatch):
    client = make_client()
    first = upload(client)
    # e.g. a prompt was edited: the pipeline fingerprint changes
    monkeypatch.setattr("slide_explainer.cache.pipeline_version", lambda: "v2")
    again = upload(client)

    assert again["cached"] is False and again["job_id"] != first["job_id"]


def test_failed_job_is_not_reused(make_client):
    def broken(pdf, out_dir, client, on_stage):
        raise RuntimeError("model is down")

    client = make_client(broken)
    first = upload(client)
    again = upload(client)

    assert again["cached"] is False and again["job_id"] != first["job_id"]


def test_export_downloads_the_deck_as_markdown(make_client):
    client = make_client()
    job_id = upload(client)["job_id"]

    r = client.get(f"/results/{job_id}/export.md")

    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert r.headers["content-disposition"].startswith('attachment; filename="Search_ A_.md"')
    assert r.text.startswith("# Search: A*")
    assert "## Slide 1: Hi" in r.text and "# Summary" in r.text and "**B** (slide 1)" in r.text


def test_export_needs_a_finished_job(make_client):
    def broken(pdf, out_dir, client, on_stage):
        raise RuntimeError("model is down")

    client = make_client(broken)
    job_id = upload(client)["job_id"]

    assert client.get(f"/results/{job_id}/export.md").status_code == 409
    assert client.get("/results/" + "0" * 32 + "/export.md").status_code == 404


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "The file is empty."),
        (b"hello, not a pdf", "This file is not a PDF."),
        (b"%PDF-1.4 broken", "This PDF is damaged and cannot be opened."),
        (make_pdf(password="pw"), "This PDF is password-protected"),
        (make_pdf(pages=3), "This PDF has 3 pages; the limit is 2."),
    ],
)
def test_bad_uploads_fail_with_the_reason_before_any_cost(make_client, monkeypatch, data, message):
    monkeypatch.setattr("slide_explainer.ingest.pdf_extractor.MAX_PAGES", 2)
    runs = []
    client = make_client(lambda *args, **kw: runs.append(1))

    job_id = upload(client, data)["job_id"]  # stored like S3 would, then checked
    status = client.get(f"/jobs/{job_id}").json()

    assert status["status"] == "failed" and status["error"].startswith(message)
    assert runs == []


def test_too_large_upload_fails(make_client, monkeypatch):
    monkeypatch.setattr("slide_explainer.ingest.pdf_extractor.MAX_UPLOAD_MB", 0)
    client = make_client()
    job_id = upload(client)["job_id"]
    assert "larger than 0 MB" in client.get(f"/jobs/{job_id}").json()["error"]


def test_restart_fails_unfinished_jobs_so_they_can_run_again(make_client, tmp_path):
    from slide_explainer.cache import cache_key
    from slide_explainer.jobs import FileJobStore, JobStatus

    key = cache_key(PDF[1])
    FileJobStore(tmp_path).save(JobStatus(job_id="a" * 32, status="processing", cache_key=key))

    client = make_client()  # "the server starts"
    status = client.get("/jobs/" + "a" * 32).json()
    again = upload(client)

    assert status["status"] == "failed" and "restarted" in status["error"]
    assert again["cached"] is False and again["job_id"] != "a" * 32


def test_done_job_lists_what_is_missing(make_client):
    def no_quiz(pdf, out_dir, client, on_stage):
        state = fake_pipeline(pdf, out_dir, client, on_stage)
        return state.model_copy(update={"warnings": ["The quiz could not be written."]})

    client = make_client(no_quiz)
    job_id = upload(client)["job_id"]
    status = client.get(f"/jobs/{job_id}").json()

    assert status["status"] == "done"
    assert status["warnings"] == [
        "1 slide has no explanation (slide 1).",  # the fake pipeline explains nothing
        "The quiz could not be written.",
    ]
