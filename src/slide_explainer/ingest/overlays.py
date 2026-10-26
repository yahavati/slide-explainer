"""Merge Beamer-style overlay pages (one slide saved as several PDF pages) into slides.

Works on plain PageInfo data so it can be tested without PDFs. Three cases per group:
- build-up: later pages only add content -> the last page is enough
- replaced content: later pages drop earlier text -> flag it, merge the text, keep key-step images
- walkthrough: one figure evolves across 3+ pages -> keep every step image
"""

import re
from collections import Counter
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import pairwise

from slide_explainer.schemas import Slide

COUNTER_RE = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")  # Beamer footer, e.g. "15/33"
TEMPLATE_SHARE = 0.5  # items on at least this share of pages are template (bars, logos)
MIN_PAGES_FOR_TEMPLATE = 10  # in tiny decks a real figure could pass the share threshold
MIN_WALKTHROUGH_STEPS = 2  # evolving steps needed, i.e. the figure changes across 3+ pages


@dataclass(frozen=True)
class PageInfo:
    number: int  # 1-based PDF page
    lines: tuple[str, ...]  # non-empty, stripped text lines
    figure: frozenset  # hashable drawing/image items (see pdf_extractor.figure_signature)
    image_path: str


def page_counter(lines: tuple[str, ...]) -> tuple[int, int] | None:
    """Return (slide number, total) from a footer line like '15/33', if present."""
    for line in reversed(lines):
        if m := COUNTER_RE.match(line):
            return int(m.group(1)), int(m.group(2))
    return None


def strip_template(pages: list[PageInfo]) -> list[PageInfo]:
    """Remove figure items that repeat on most pages (header/footer parts, logos)."""
    if len(pages) < MIN_PAGES_FOR_TEMPLATE:
        return pages
    counts = Counter(item for p in pages for item in p.figure)
    template = {item for item, c in counts.items() if c >= TEMPLATE_SHARE * len(pages)}
    return [replace(p, figure=p.figure - template) for p in pages]


def is_evolving(a: frozenset, b: frozenset) -> bool:
    """Same figure still on screen (shared items) but changed."""
    return bool(a & b) and a != b


def is_walkthrough(group: list[PageInfo]) -> bool:
    steps = sum(is_evolving(a.figure, b.figure) for a, b in pairwise(group))
    return steps >= MIN_WALKTHROUGH_STEPS


def group_pages(pages: list[PageInfo]) -> list[list[PageInfo]]:
    counters = [page_counter(p.lines) for p in pages]
    totals = {c[1] for c in counters if c}
    use_counter = len(totals) == 1 and sum(c is not None for c in counters) >= len(pages) / 2

    groups: list[list[PageInfo]] = []
    for i, page in enumerate(pages):
        if i > 0 and _same_slide(pages[i - 1], page, counters[i - 1], counters[i], use_counter):
            groups[-1].append(page)
        else:
            groups.append([page])
    return groups


def _same_slide(prev, page, prev_counter, counter, use_counter) -> bool:
    if use_counter:
        return counter is not None and prev_counter is not None and counter[0] == prev_counter[0]
    # Fallback without a counter: same title, and the page builds on the previous one.
    if not prev.lines or not page.lines or prev.lines[0] != page.lines[0]:
        return False
    return set(prev.lines) <= set(page.lines) or is_evolving(prev.figure, page.figure)


def merge_text(group: list[PageInfo]) -> list[str]:
    """Union of all pages' lines, each kept in its place in reading order."""
    merged = list(group[0].lines)
    for page in group[1:]:
        new = list(page.lines)
        out: list[str] = []
        matcher = SequenceMatcher(a=merged, b=new, autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag in ("equal", "delete", "replace"):
                out += merged[i1:i2]  # keep lines this page dropped
            if tag in ("insert", "replace"):
                out += new[j1:j2]
        merged = out
    return merged


def key_steps(group: list[PageInfo], walkthrough: bool, missing_text: bool) -> list[PageInfo]:
    if walkthrough:
        return list(group)
    if not missing_text:
        return [group[-1]]
    # Keep each page whose content (text or figure) disappears on the next page, plus the last.
    kept = [a for a, b in pairwise(group) if set(a.lines) - set(b.lines) or a.figure - b.figure]
    return kept + [group[-1]]


def build_slides(pages: list[PageInfo], merge: bool = True) -> list[Slide]:
    pages = strip_template(pages)
    groups = group_pages(pages) if merge else [[p] for p in pages]
    return [_to_slide(i, g) for i, g in enumerate(groups, start=1)]


def _to_slide(index: int, group: list[PageInfo]) -> Slide:
    last = group[-1]
    merged = merge_text(group)
    missing_text = bool(set(merged) - set(last.lines))
    walkthrough = is_walkthrough(group)
    return Slide(
        index=index,
        image_path=last.image_path,
        raw_text="\n".join(merged),
        source_pages=[p.number for p in group],
        step_image_paths=[p.image_path for p in key_steps(group, walkthrough, missing_text)],
        is_walkthrough=walkthrough,
        last_page_missing_text=missing_text,
    )
