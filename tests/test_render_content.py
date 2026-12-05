"""Tests for the streak chart's layout: what goes in a row of labels and in a
tile when the columns get narrow.

The drawing is plotnine's problem; what can quietly go wrong here is labels
printing into each other on a long run ("1011121314…") or text overflowing
its tile, which the column-width arithmetic decides before anything is drawn.
"""

from render_content import game_counts, keep_apart, text_inches, tile_text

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
