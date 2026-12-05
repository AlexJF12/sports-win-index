"""Tests for the streak chart's layout: what goes in a row of labels and in a
tile when the columns get narrow, and how one team's run wraps into cards.

What can quietly go wrong here is labels printing into each other on a long
run ("1011121314…") or text overflowing its tile, which the arithmetic
decides before anything is drawn; the drawing itself gets a smoke test.
"""

from datetime import date, timedelta

from PIL import Image

from render_content import (GRID_MAX, game_counts, grid_shape, keep_apart, render_timeline,
                            run_teams, text_inches, tile_text)

HEAD_PT = 9


def fixed(n):
    return [(n + 1, f"{n + 1}?", text_inches(f"{n + 1}?", HEAD_PT, "bold"))]


def clear(xs, col_in, n):
    """Every pair of printed game numbers (and the "next?" label) clears."""
    labels = [(x, text_inches(str(x), HEAD_PT, "bold")) for x in xs] + \
             [(n + 1, text_inches(f"{n + 1}?", HEAD_PT, "bold"))]
    return all(abs(a - b) * col_in >= (wa + wb) / 2
               for i, (a, wa) in enumerate(labels) for b, wb in labels[i + 1:])


def test_a_short_run_numbers_every_game():
    assert game_counts(9, fixed(9), HEAD_PT, 0.56) == list(range(1, 10))


def test_a_long_run_counts_in_an_even_step_and_nothing_overlaps():
    # Cleveland's 29 straight: about a quarter inch a column
    xs = game_counts(29, fixed(29), HEAD_PT, 0.26)
    steps = {b - a for a, b in zip(xs, xs[1:])}
    assert len(steps) == 1 and steps.pop() > 1, xs
    assert clear(xs, 0.26, 29)


def test_keep_apart_keeps_the_first_of_two_that_collide():
    kept = keep_apart([(1, "first", 0.5), (1.2, "second", 0.5), (3, "third", 0.5)], 1.0)
    assert [label for _, label, _ in kept] == ["first", "third"]


GAMES = [{"opponent": "WPG", "home": False, "score": "123-117"},
         {"opponent": "NY", "home": True, "score": "3-2"}]


def test_a_wide_tile_carries_the_matchup_and_the_score():
    top, bottom, _ = tile_text(GAMES, 0.6)
    assert top == ["@ WPG", "vs NY"] and bottom == ["123-117", "3-2"]


def test_a_narrow_tile_gives_up_the_vs_before_the_score_and_both_before_overflowing():
    top, bottom, size = tile_text(GAMES, 0.40)
    assert all(text_inches(t, size, "bold") <= 0.40 for t in top)
    assert tile_text(GAMES, 0.05) == (None, None, 6.5)


def test_a_score_that_only_fits_in_small_type_is_dropped_rather_than_shrunk():
    # 0.40in holds "123-117" only below the readable floor: keep the names, big
    top, bottom, size = tile_text(GAMES, 0.40)
    assert bottom is None and size >= 8


def test_a_short_tile_drops_the_second_line():
    assert tile_text(GAMES, 0.6, tile_h=0.6)[1] is not None
    assert tile_text(GAMES, 0.6, tile_h=0.25)[1] is None


def test_a_short_run_of_cards_is_one_chain():
    cols, rows, size = grid_shape(6, 7.5, 2.6, 0.08)       # lead-in, 4 games, next
    assert (cols, rows, size) == (6, 1, GRID_MAX)


def test_a_long_run_of_cards_wraps_and_fits():
    for cells in (9, 12, 23, 31):
        cols, rows, size = grid_shape(cells, 7.5, 2.6, 0.08)
        assert cols * rows >= cells and rows > 1
        assert cols * size + (cols - 1) * 0.08 <= 7.5 + 1e-9
        assert rows * size + (rows - 1) * 0.08 <= 2.6 + 1e-9
        assert 0.5 < size <= GRID_MAX


def streak_finding(nicknames, kind="W"):
    """A run in the shape detect_streak leaves it, one game a day."""
    start = date(2026, 11, 1)
    other = {"W": "L", "L": "W"}[kind]
    games = [{"date": (start + timedelta(days=i)).strftime("%Y%m%d"), "nickname": nick,
              "opponent": "NYR" if i % 2 else "CLE", "home": i % 2 == 0,
              "score": "3-2" if kind == "W" else "2-3", "weighted": 1.0,
              "result": kind if i else other, "phase": "streak" if i else "before"}
             for i, nick in enumerate(nicknames)]
    run = games[1:]
    return {"kind": "streak", "direction": "hot" if kind == "W" else "cold",
            "city": "Chicago", "label": "Chicago: Bulls/Bears",
            "headline": f"Chicago's teams have won {len(run)} straight",
            "streak": {"type": kind, "length": len(run), "teams": run_teams(run)},
            "timeline": games, "images": ["chicago_timeline.png"]}


def test_both_layouts_render_at_the_card_size(tmp_path):
    for name, nicks in (("one", ["Bulls"] * 8),
                        ("two", ["Bears"] + ["Bulls", "Bears"] * 5),
                        ("long", ["Bears"] + ["Bulls"] * 25 + ["Bears"] * 4)):
        path = tmp_path / "chicago_timeline.png"
        render_timeline({}, streak_finding(nicks), str(path))
        assert Image.open(path).size == (1600, 900), name
