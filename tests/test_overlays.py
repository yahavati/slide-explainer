from slide_explainer.ingest.overlays import (
    PageInfo,
    build_slides,
    page_counter,
    strip_template,
)


def page(n: int, *lines: str, figure=()) -> PageInfo:
    return PageInfo(n, tuple(lines), frozenset(figure), f"p{n}.png")


def test_page_counter():
    assert page_counter(("Title", "15/33")) == (15, 33)
    assert page_counter(("Title", "no counter here")) is None


def test_groups_by_counter_and_keeps_uncounted_pages_single():
    pages = [
        page(1, "Deck title"),
        page(2, "Intro", "2/3"),
        page(3, "Intro", "more", "2/3"),
        page(4, "Next", "3/3"),
    ]
    slides = build_slides(pages)
    assert [s.source_pages for s in slides] == [[1], [2, 3], [4]]
    assert [s.index for s in slides] == [1, 2, 3]


def test_build_up_keeps_only_last_page():
    pages = [page(1, "T", "a", "1/1"), page(2, "T", "a", "b", "1/1")]
    (slide,) = build_slides(pages)
    assert not slide.last_page_missing_text
    assert not slide.is_walkthrough
    assert slide.step_image_paths == ["p2.png"]
    assert slide.image_path == "p2.png"
    assert slide.raw_text == "T\na\nb\n1/1"


def test_replaced_content_merges_text_in_place_and_keeps_key_steps():
    # Same shape as PDF pages 5-8 of the informed-search deck: each page opens one heading.
    pages = [
        page(5, "T", "A", "B", "C", "2/2"),
        page(6, "T", "A", "a1", "a2", "B", "C", "2/2"),
        page(7, "T", "A", "B", "b1", "C", "2/2"),
        page(8, "T", "A", "B", "C", "c1", "2/2"),
    ]
    (slide,) = build_slides(pages)
    assert slide.last_page_missing_text
    assert slide.raw_text.splitlines() == ["T", "A", "a1", "a2", "B", "b1", "C", "c1", "2/2"]
    # Page 5 is contained in page 6, so it's skipped; 6 and 7 lose content on the next page.
    assert slide.step_image_paths == ["p6.png", "p7.png", "p8.png"]


def test_walkthrough_keeps_every_step():
    pages = [
        page(1, "Run example", "1/1", figure={"node A", "node B red"}),
        page(2, "Run example", "1/1", figure={"node A", "node B green"}),
        page(3, "Run example", "1/1", figure={"node A", "node B green", "node C"}),
    ]
    (slide,) = build_slides(pages)
    assert slide.is_walkthrough
    assert slide.step_image_paths == ["p1.png", "p2.png", "p3.png"]


def test_picture_that_appears_and_disappears_is_not_a_walkthrough():
    pages = [
        page(1, "T", "x", "1/1"),
        page(2, "T", "y", "1/1", figure={"8-puzzle picture"}),
        page(3, "T", "z", "1/1"),
    ]
    (slide,) = build_slides(pages)
    assert not slide.is_walkthrough
    assert slide.last_page_missing_text


def test_fallback_without_counter_uses_title_and_build_up():
    pages = [page(1, "T1", "a"), page(2, "T1", "a", "b"), page(3, "T2", "c")]
    slides = build_slides(pages)
    assert [s.source_pages for s in slides] == [[1, 2], [3]]


def test_no_merge_gives_one_slide_per_page():
    pages = [page(1, "T", "a", "1/1"), page(2, "T", "a", "b", "1/1")]
    assert len(build_slides(pages, merge=False)) == 2


def test_strip_template_removes_items_on_most_pages():
    pages = [page(i, "x", figure={"footer bar", f"figure {i}"}) for i in range(1, 11)]
    stripped = strip_template(pages)
    assert all("footer bar" not in p.figure for p in stripped)
    assert stripped[0].figure == {"figure 1"}
