"""The local API with a fake pipeline: no PDF processing, no LLM calls, no cost."""

import json

import pytest
from fastapi.testclient import TestClient

from slide_explainer import api
from slide_explainer.llm.cost import CallRecord, Usage
from slide_explainer.schemas import DeckState, Slide

PDF = ("deck.pdf", b"%PDF-1.4 fake", "application/pdf")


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
    for name, data in {
        "slides.json": slides,
        "deck_map.json": {"deck_title": "T"},
        "explanations.json": {},
        "transitions.json": {},
        "quiz.json": [],
    }.items():
        (out_dir / name).write_text(json.dumps(data), encoding="utf-8")
    (out_dir / "summary.md").write_text("sum", encoding="utf-8")


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "LLMClient", lambda tracker: type("C", (), {"tracker": tracker})())
    monkeypatch.setattr(api, "save_results", fake_save)

    def make(pipeline=fake_pipeline):
        return TestClient(api.create_app(tmp_path, pipeline))

    return make


def test_upload_runs_job_to_done(make_client):
    client = make_client()

    job = client.post("/upload", files={"file": PDF}).json()
    # TestClient runs background tasks before returning, so the job is already finished
    status = client.get(f"/jobs/{job['job_id']}").json()

    assert job["status"] == "processing"
    assert status["status"] == "done" and status["stage"] == "done"
    assert status["done"] == 1 and status["total"] == 1 and status["cost_usd"] == 0.5


def test_rejects_non_pdf(make_client):
    r = make_client().post("/upload", files={"file": ("a.txt", b"x", "text/plain")})
    assert r.status_code == 400


def test_unknown_job_is_404(make_client):
    client = make_client()
    assert client.get("/jobs/" + "0" * 32).status_code == 404
    assert client.get("/jobs/not-an-id").status_code == 404


def test_failed_pipeline_reports_error(make_client):
    def broken(pdf, out_dir, client, on_stage):
        raise RuntimeError("model is down")

    client = make_client(broken)
    job_id = client.post("/upload", files={"file": PDF}).json()["job_id"]

    status = client.get(f"/jobs/{job_id}").json()
    assert status["status"] == "failed" and status["error"] == "model is down"
    assert client.get(f"/jobs/{job_id}/deck").status_code == 409  # no results to show


def test_deck_gives_browser_paths_and_files_are_served(make_client):
    client = make_client()
    job_id = client.post("/upload", files={"file": PDF}).json()["job_id"]

    deck = client.get(f"/jobs/{job_id}/deck").json()
    image = deck["slides"][0]["image_path"]

    assert image == "pages/page_001.png" and deck["summary"] == "sum"
    assert client.get(f"/jobs/{job_id}/files/{image}").content == b"png"


def test_files_cannot_leave_the_job_folder(make_client, tmp_path):
    (tmp_path / "secret.env").write_text("KEY", encoding="utf-8")
    client = make_client()
    job_id = client.post("/upload", files={"file": PDF}).json()["job_id"]

    assert client.get(f"/jobs/{job_id}/files/..%2Fsecret.env").status_code == 404
    assert client.get(f"/jobs/{job_id}/files/missing.png").status_code == 404


def test_same_pdf_twice_runs_once(make_client):
    runs = []

    def counting(pdf, out_dir, client, on_stage):
        runs.append(pdf)
        return fake_pipeline(pdf, out_dir, client, on_stage)

    client = make_client(counting)
    first = client.post("/upload", files={"file": PDF}).json()
    second = client.post("/upload", files={"file": PDF}).json()

    assert len(runs) == 1  # no second pipeline run, so no new cost
    assert first["cached"] is False
    assert second["cached"] is True and second["job_id"] == first["job_id"]
    assert second["status"] == "done" and second["cost_usd"] == 0.5  # the first run's cost


def test_different_pdf_runs_again(make_client):
    client = make_client()
    first = client.post("/upload", files={"file": PDF}).json()
    other = client.post("/upload", files={"file": ("b.pdf", b"%PDF-1.4 other", "x")}).json()

    assert other["cached"] is False and other["job_id"] != first["job_id"]


def test_changed_pipeline_runs_again(make_client, monkeypatch):
    client = make_client()
    first = client.post("/upload", files={"file": PDF}).json()
    # e.g. a prompt was edited: the pipeline fingerprint changes
    monkeypatch.setattr("slide_explainer.cache.pipeline_version", lambda: "v2")
    again = client.post("/upload", files={"file": PDF}).json()

    assert again["cached"] is False and again["job_id"] != first["job_id"]


def test_failed_job_is_not_reused(make_client):
    def broken(pdf, out_dir, client, on_stage):
        raise RuntimeError("model is down")

    client = make_client(broken)
    first = client.post("/upload", files={"file": PDF}).json()
    again = client.post("/upload", files={"file": PDF}).json()

    assert again["cached"] is False and again["job_id"] != first["job_id"]
