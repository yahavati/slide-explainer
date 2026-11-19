from eval.key_points import read_key_points, strip_previews, template
from slide_explainer.schemas import Slide


def slide(i: int, text: str) -> Slide:
    return Slide(index=i, image_path=f"p{i}.png", raw_text=text)


def test_template_round_trip_reads_only_filled_points(tmp_path):
    md = template("Deck", [slide(1, "Title"), slide(2, "Heuristics\nh(s) estimates"), slide(3, "")])
    assert "## Slide 2\n> Heuristics h(s) estimates" in md  # preview on one line

    empty = "## Slide 2\n> Heuristics h(s) estimates\n\n- "
    filled = md.replace(empty, empty + "h estimates the cost to a goal\n- h(goal) = 0")
    path = tmp_path / "key_points.md"
    path.write_text(filled, encoding="utf-8")

    # slides 1 and 3 kept their empty "- " bullet: left out
    assert read_key_points(path) == {2: ["h estimates the cost to a goal", "h(goal) = 0"]}


def test_hebrew_points_survive(tmp_path):
    path = tmp_path / "key_points.md"
    path.write_text("## Slide 4\n> טקסט\n\n- אלגוריתם גנטי משלב בחירה ומוטציה\n", encoding="utf-8")

    assert read_key_points(path) == {4: ["אלגוריתם גנטי משלב בחירה ומוטציה"]}


def test_strip_previews_keeps_the_points(tmp_path):
    md = "## Slide 2\n> slide text, maybe an email\n\n- point one\n- point two\n"
    before, after = tmp_path / "a.md", tmp_path / "b.md"
    before.write_text(md, encoding="utf-8")
    after.write_text(strip_previews(md), encoding="utf-8")

    assert ">" not in after.read_text(encoding="utf-8")
    assert read_key_points(after) == read_key_points(before) == {2: ["point one", "point two"]}
