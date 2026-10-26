from pydantic import BaseModel


class Slide(BaseModel):
    index: int  # deck slide number, starting at 1 (not the PDF page number)
    image_path: str  # PNG of the slide's last page (UI thumbnail)
    raw_text: str  # combined text of all the slide's pages, in reading order
    source_pages: list[int] = []  # PDF pages (1-based) merged into this slide
    step_image_paths: list[str] = []  # images an explainer should see, in order
    is_walkthrough: bool = False  # a figure evolves across the pages (worked example)
    last_page_missing_text: bool = False  # earlier pages had text the last page lacks


class SlideExplanation(BaseModel):
    slide_index: int  # matches Slide.index
    title: str
    explanation: str
    key_points: list[str]
    terms: dict[str, str]  # term -> short definition


class QuizQuestion(BaseModel):
    question: str
    options: list[str]
    answer_index: int  # 0-based index into options
    source_slides: list[int]


class BaselineResult(BaseModel):
    """Output of the single-call baseline; uses the same parts as the multi-agent system."""

    explanations: list[SlideExplanation]
    summary: str
    quiz: list[QuizQuestion]
