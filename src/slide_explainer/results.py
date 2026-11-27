"""The finished files the browser reads, the same locally and in AWS.

After a run, every job folder gets:
  deck.json     everything the presentation needs, in one file
  export.md     the whole explained deck as one Markdown file (the download)
  pages/*.png   the slide images (written by the extractor)
The browser reads them at RESULTS_BASE/<job_id>/<path>: locally from the FastAPI server,
in AWS from S3 through CloudFront. Nothing else in the folder (input.pdf, job.json) is public.

ResultStore.publish makes a finished job's files readable: locally they already are (the
server reads the job folder); in AWS, S3ResultStore (Part 1b) uploads them to S3.
"""

import json
import re
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from slide_explainer.export import deck_markdown
from slide_explainer.schemas import DeckMap, QuizQuestion, SlideExplanation, Transition

PUBLIC_FILES = ("deck.json", "export.md")  # plus everything under pages/
NOT_IN_FILE_NAMES = re.compile(r'[\\/:*?"<>|\x00-\x1f]')  # not allowed in Windows file names


def is_public(path: str) -> bool:
    """May the browser read this file of a finished job?"""
    return path in PUBLIC_FILES or path.startswith("pages/")


def web_path(path: str) -> str:
    """A saved image path (a Windows disk path) -> a path the browser can ask for."""
    return "pages/" + path.replace("\\", "/").rsplit("/", 1)[-1]


def read(folder: Path, name: str):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def deck_data(folder: Path) -> dict:
    """Everything the presentation needs, from the files save_results wrote."""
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


def export_text(deck: dict) -> str:
    """The whole deck as one Markdown file: lecture, summary, quiz, answers."""
    explanations = [SlideExplanation.model_validate(e) for e in deck["explanations"]]
    transitions = [Transition.model_validate(t) for t in deck["transitions"]]
    return deck_markdown(
        DeckMap.model_validate(deck["deck_map"]),
        {e.slide_index: e for e in explanations},
        {t.before_slide: t for t in transitions},
        len(deck["slides"]),
        deck["summary"],
        [QuizQuestion.model_validate(q) for q in deck["quiz"]],
    )


def write_public_files(folder: Path) -> None:
    """After a run: write deck.json and export.md next to the other output files."""
    deck = deck_data(folder)
    (folder / "deck.json").write_text(json.dumps(deck, ensure_ascii=False), encoding="utf-8")
    (folder / "export.md").write_text(export_text(deck), encoding="utf-8")


def export_title(folder: Path) -> str:
    """The name the download is saved as: the deck title + .md."""
    return read(folder, "deck_map.json")["deck_title"] + ".md"


def attachment(name: str) -> str:
    """A Content-Disposition header that makes the browser save the file as `name`.

    filename="..." must be plain ASCII, so a Hebrew name also goes in filename*=UTF-8''<%-codes>
    (RFC 6266); browsers prefer filename*, and older ones fall back to the plain name.
    """
    name = NOT_IN_FILE_NAMES.sub("_", name).strip()
    plain = name if name.isascii() else "deck.md"
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"


class ResultStore(Protocol):
    """Where the browser reads finished results from. Local now, S3 in AWS (Part 1b)."""

    def publish(self, job_id: str, folder: Path) -> None:
        """Make the public files of a finished job (in `folder`) readable by the browser."""
        ...


class LocalResultStore:
    """The local server reads the job folder directly, so there is nothing to copy."""

    def publish(self, job_id: str, folder: Path) -> None:
        pass
