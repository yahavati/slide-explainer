from typing import Literal

from pydantic import BaseModel

SlideType = Literal["text", "diagram", "formula", "code", "table", "title"]
SlideRole = Literal["intro", "definition", "example", "deep_dive", "recap", "other"]
TransitionKind = Literal["deck_intro", "continue", "new_section", "return", "deck_outro"]


class Slide(BaseModel):
    index: int  # deck slide number, starting at 1 (not the PDF page number)
    image_path: str  # PNG of the slide's last page (UI thumbnail)
    raw_text: str  # combined text of all the slide's pages, in reading order
    source_pages: list[int] = []  # PDF pages (1-based) merged into this slide
    step_image_paths: list[str] = []  # images an explainer should see, in order
    is_walkthrough: bool = False  # a figure evolves across the pages (worked example)
    last_page_missing_text: bool = False  # earlier pages had text the last page lacks


class Section(BaseModel):
    title: str  # e.g. "Heuristics"
    first_slide: int
    last_slide: int
    summary: str  # 1-2 sentences: what this section teaches


class Concept(BaseModel):
    name: str  # e.g. "admissible heuristic"
    defined_on_slide: int  # where it is first explained


class DeckMap(BaseModel):
    deck_title: str
    main_topic: str
    audience_level: Literal["intro", "intermediate", "advanced"]
    sections: list[Section]
    key_concepts: list[Concept]
    slide_roles: dict[int, SlideRole]  # slide number -> its role in the deck
    depends_on: dict[int, list[int]]  # slide number -> earlier slides it relies on


class RouteDecision(BaseModel):
    slide_index: int
    slide_type: SlideType
    confidence: float  # 0-1: how sure the router is


class SlideExplanation(BaseModel):
    slide_index: int  # matches Slide.index
    title: str
    explanation: str
    key_points: list[str]
    terms: dict[str, str]  # term -> short definition
    step_notes: list[str] = []  # one note per step image, in order; empty for one image


class Review(BaseModel):
    slide_index: int
    approved: bool  # false = at least one invented or wrong claim
    issues: list[str]  # one line per problem; empty when approved


class Transition(BaseModel):
    before_slide: int  # the slide it leads into; deck_outro uses last slide + 1
    kind: TransitionKind  # decided in code from the DeckMap, never by the model
    text: str = ""  # written by the LLM (empty until then)
    closes_section: str | None = None  # new_section: the section we leave
    opens_section: str | None = None  # new_section: the section we enter
    return_to_slide: int | None = None  # return: the earlier slide we go back to


class TransitionText(BaseModel):
    before_slide: int
    text: str


class TransitionTexts(BaseModel):
    """The Transition agent's answer: the texts for one group (a section, or intro/outro)."""

    transitions: list[TransitionText]


class QuizQuestion(BaseModel):
    question: str
    options: list[str]
    answer_index: int  # 0-based index into options
    source_slides: list[int]
    explanation: str = ""  # why the answer is right (empty in older outputs)


class Quiz(BaseModel):
    """The Quiz agent's answer: all the deck's questions."""

    questions: list[QuizQuestion]


class Chunk(BaseModel):
    """One approved slide in the vector store: slide text + explanation, with map metadata."""

    id: str  # "<deck>:<slide>"
    deck: str  # one store holds many decks; queries filter by deck
    slide_index: int
    section: str
    role: SlideRole
    concepts: list[str]
    text: str


class BaselineResult(BaseModel):
    """Output of the single-call baseline; uses the same parts as the multi-agent system."""

    explanations: list[SlideExplanation]
    summary: str
    quiz: list[QuizQuestion]


class DeckState(BaseModel):
    """The data passed between the pipeline's nodes. Each node fills its own fields."""

    pdf_path: str  # input: the deck to process
    slides: list[Slide] = []  # filled by: extract
    deck_map: DeckMap | None = None  # filled by: map
    routes: dict[int, RouteDecision] = {}  # filled by: route
    explanations: dict[int, SlideExplanation] = {}  # filled by: explain (failed slides missing)
    first_pass: dict[int, SlideExplanation] = {}  # filled by: explain (before any rewrite; eval)
    reviews: dict[int, Review] = {}  # filled by: critic (only for the current explanation)
    review_history: list[Review] = []  # every review ever made, in order (filled by: critic)
    retries: dict[int, int] = {}  # slide -> rewrites after a rejection (filled by: revise)
    transitions: dict[int, Transition] = {}  # filled by: transitions (key = before_slide)
    summary: str | None = None  # filled by: summarize
    quiz: list[QuizQuestion] = []  # filled by: quiz
    # parts that failed but were skipped, so the paid explanations are kept
    warnings: list[str] = []  # filled by: transitions, summarize, quiz
    cost_usd: float = 0.0  # total so far, updated after each LLM node
