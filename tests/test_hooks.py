"""Tests for hooks.py — the words that go to Bluesky.

Three things are held for every variant of every type: it fits without being
trimmed, it never says "weighted", and the wording turns from one post of a
type to the next.
"""

from datetime import date

import pytest

import hooks
from share_bluesky import TEXT_LIMIT, compose

URL = "https://alexjf12.github.io/sports-win-index/content/posts/2026-11-15/timemachine.html"
# the longest names on the map, so a variant that fits these fits anything
LONG, LONG_2 = "Salt Lake City", "Oklahoma City"
# the longest foot discovery.py can write: the longest team tag and two leagues
TAGS = ["GoldenKnights", "NBA", "NHL"]
LABEL = "Minnesota: Timberwolves/Golden Knights/Trail Blazers/Diamondbacks"

FACTS = {"date": "2026-11-15", "year": 2026, "city": LONG, "label": LABEL.replace("Minnesota", LONG),
         "season": {"w": 182, "l": 125, "t": 1, "games": 308},
         "recent": {"w": 17, "l": 12, "t": 0, "games": 29,
                    "longest": {"type": "W", "length": 6}},
         "month": {"w": 10, "l": 13, "t": 0, "games": 23, "name": "September",
                   "in_progress": True, "place": 16, "worse": 1, "field": 17}}


def team(nick, w, l, streak=None):
    row = {"w": w, "l": l, "t": 0, "games": w + l, "weighted": 3.0 * (w - l)}
    return {"nickname": nick, "week": row, "month": row, "streak": streak}


def finding(kind, direction="cold", **extra):
    return {"kind": kind, "direction": direction, "city": LONG,
            "headline": f"{LONG}'s teams have lost 17 straight — their longest since "
                        f"September 30, 2015",
            "month_totals": {"w": 10, "l": 13, "t": 0, "games": 23, "weighted": -9.0},
            "per_team": [team("Timberwolves", 0, 4, {"type": "L", "length": 12}),
                         team("Golden Knights", 1, 3, {"type": "L", "length": 5})],
            **extra}


# the longest split a run can have: four teams, the longest nicknames on the map
FOUR = [{"nickname": "Timberwolves", "games": 6}, {"nickname": "Golden Knights", "games": 5},
        {"nickname": "Trail Blazers", "games": 4}, {"nickname": "Diamondbacks", "games": 2}]
FINDINGS = [
    finding("streak", streak={"type": "L", "length": 17, "record": False, "prior_best": 18,
                              "teams": FOUR}),
    finding("streak", "hot", streak={"type": "W", "length": 17, "record": True,
                                     "prior_best": 12, "teams": FOUR[:2]}),
    finding("streak", "hot", streak={"type": "W", "length": 9, "record": False,
                                     "prior_best": 30, "teams": FOUR[:1]}),
    finding("year", year={"rank": 1, "totals": {"w": 113, "l": 179, "t": 0}}),
    finding("month", rank=1, basis="all"),
    finding("turnaround", "hot"),
    finding("climb", climb={"from": 31, "to": 37, "field": 88}),
]
# a head-to-head between the two longest names, with the longest nicknames
# and records on the map, for every angle h2h_angles.py can find
def h2h(kind, **extra):
    team = lambda lg, nick: {"league": lg, "nickname": nick, "w": 182, "l": 125, "t": 1,
                             "weighted": 10.0}
    facts = {"city_a": LONG, "city_b": LONG_2, "field": 49, "ref": date(2026, 11, 15),
             "a": {"group": {"city": LONG}, "place": 11}, "b": {"group": {"city": LONG_2},
                                                              "place": 13},
             "leagues_a": {"mlb": team("mlb", "Diamondbacks"), "nba": team("nba", "Timberwolves"),
                           "nfl": team("nfl", "Commanders")},
             "leagues_b": {"mlb": team("mlb", "Blue Jays"), "nba": team("nba", "Trail Blazers"),
                           "nhl": team("nhl", "Golden Knights"), "nfl": team("nfl", "Buccaneers")}}
    return {"angle": kind, "facts": facts, **extra}


SINCE = {"w": 182, "l": 125, "t": 1}
LEAGUE_ANGLE = {"top": "mlb", "shared": ["mlb", "nba", "nfl"], "a_wins": ["mlb"],
                "b_wins": ["nba", "nfl"], "unmatched": "nhl"}
H2H = {
    "comeback": h2h("comeback", low_day=date(2026, 9, 29), then=(48, 12), deficit=80.0,
                    since_a=SINCE, since_b=SINCE),
    "comeback no places": h2h("comeback", low_day=date(2026, 9, 29), then=None,
                              since_a=SINCE, since_b=SINCE),
    "closing": h2h("closing", peak_day=date(2026, 9, 14), share=0.62,
                   pass_day=date(2026, 12, 26), since_a=SINCE, since_b=SINCE),
    "closing late": h2h("closing", peak_day=date(2026, 9, 14), share=0.97,
                        pass_day=date(2027, 1, 12), since_a=SINCE, since_b=SINCE),
    "level": h2h("level", team="Golden Knights", any=False),
    "split": h2h("leagues", variant="split", **LEAGUE_ANGLE),
    "split even": h2h("leagues", variant="split", **{**LEAGUE_ANGLE, "a_wins": ["mlb", "nfl"],
                                                     "shared": ["mlb", "nba", "nfl", "nhl"],
                                                     "unmatched": None}),
    "flip": h2h("leagues", variant="flip", **LEAGUE_ANGLE),
    "one": h2h("leagues", variant="one", **{**LEAGUE_ANGLE, "unmatched": "nba"}),
    "history never": h2h("history", past=[{}] * 16, ahead=[], last=None),
    "history rare": h2h("history", past=[{}] * 16, ahead=[2011, 2015, 2016, 2025], last=2025),
    "meetings": h2h("meetings", won_a=2, won_b=11, games=13),
}
GAME = "Golden Knights 116, Timberwolves 112"

RUN = {"city": LONG, "type": "W", "length": 13}
COLD = {"city": LONG_2, "type": "L", "length": 17}
CHAMP = {"w": 22, "l": 7, "t": 0}
RACE = {"leader": {"city": LONG, "w": 14, "l": 1, "t": 0},
        "runner_up": {"city": LONG_2, "w": 10, "l": 3, "t": 0},
        "month_name": "September", "month": 9, "year": 2026, "day": 12, "days": 30,
        "final": False, "banner_number": 27, "since": 2010}

WRITERS = {
    "daily": lambda n: hooks.daily_hook(FACTS, n),
    "hotcold": lambda n: hooks.hotcold_hook(RUN, COLD, "Timberwolves 6, Golden Knights 5, "
                                            "Diamondbacks 2", "Thunder", n),
    **{f"h2h {name}": (lambda n, angle=angle: hooks.h2h_hook(angle, GAME, n))
       for name, angle in H2H.items()},
    "timemachine": lambda n: hooks.timemachine_hook(
        LONG, "September", 2018, "8 years ago", CHAMP,
        {"nickname": "Timberwolves", "w": 12, "l": 3}, (39, 48), n),
    "guess": lambda n: hooks.guess_hook(
        ["Four teams (MLB/NBA/NHL/NFL)", "164-147-1 this year, 10th of 49 cities",
         "Best year on record: 2024. Worst: 2011"], n),
    "banner": lambda n: hooks.banner_hook(RACE, n),
    "banner won": lambda n: hooks.banner_hook({**RACE, "final": True}, n),
    **{f"record {f['kind']} {f['direction']} {i}": (lambda n, f=f: hooks.record_hook(f, n))
       for i, f in enumerate(FINDINGS)},
}


@pytest.mark.parametrize("name", WRITERS)
def test_every_variant_fits_untrimmed_with_hashtags_and_speaks_plainly(name):
    for n in range(12):
        text, _ = compose(WRITERS[name](n), URL, TAGS)
        assert len(text) <= TEXT_LIMIT and "…" not in text, (name, n, text)
        assert "weighted" not in text


@pytest.mark.parametrize("name", WRITERS)
def test_the_wording_turns_from_one_post_to_the_next(name):
    said = [WRITERS[name](n) for n in range(5)]
    assert all(a != b for a, b in zip(said, said[1:]))
    assert len(set(said)) >= 3


def test_a_month_in_the_middle_of_its_record_is_not_ranked_out_loud():
    middle = {**FACTS, "month": {**FACTS["month"], "place": 8, "worse": 8}}
    assert "on record" not in hooks.daily_hook(middle)
    assert "second-worst of the 17 on record" in hooks.daily_hook(FACTS)


def test_a_small_sample_turnaround_is_not_a_story():
    quick = {**finding("turnaround", "hot"),
             "month_totals": {"w": 3, "l": 4, "t": 0, "games": 7}}
    assert hooks.record_score(quick) < 0.5 < hooks.record_score(FINDINGS[1])


def test_the_same_two_cities_again_is_less_of_a_story():
    assert hooks.hotcold_score(RUN, COLD, [LONG, LONG_2]) < \
        hooks.hotcold_score(RUN, COLD, [LONG]) < hooks.hotcold_score(RUN, COLD)


def test_two_cities_near_the_top_outrank_two_near_the_bottom():
    low = h2h("level", team="Twins", any=True)
    low["facts"] = {**low["facts"], "a": {"place": 41}, "b": {"place": 44}}
    top = h2h("level", team="Twins", any=True)
    for angle in (low, top):
        angle["score"] = 0.5
    assert hooks.h2h_score(top, True) > hooks.h2h_score(low, True)


def test_a_head_to_head_is_less_of_a_story_without_a_game_or_told_lately():
    angle = {**H2H["comeback"], "score": 0.8}
    fresh = hooks.h2h_score(angle, True)
    assert hooks.h2h_score(angle, False) < fresh
    # the same kind of story as the last head-to-head, or the one before
    assert hooks.h2h_score(angle, True, ["comeback"]) < \
        hooks.h2h_score(angle, True, ["closing", "comeback"]) < fresh
    # and the same city again, however the story is told
    assert hooks.h2h_score(angle, True, recent_cities={LONG, LONG_2}) < \
        hooks.h2h_score(angle, True, recent_cities={LONG}) < fresh


def test_a_head_to_head_says_its_angle_in_plain_words():
    assert hooks.h2h_title(H2H["split"]) == f"Team for team, {LONG_2} beats {LONG} 2-1"
    assert hooks.h2h_title(H2H["flip"]) == f"Take baseball out and {LONG_2} is ahead of {LONG}"
    assert hooks.h2h_title(H2H["closing late"]) == \
        f"{LONG_2} has wiped out nearly all of {LONG}'s lead since Sep 14"
    assert "after the year ends" in hooks.h2h_hook(H2H["closing late"], None, 0)
    # the fullest version; with these two names a hook trims it to fit
    claim, evidence, ask = hooks.h2h_lines(H2H["split"], 0)
    assert evidence[0].endswith("and no hockey team to match the Golden Knights (182-125-1).")
    assert ask == f"{LONG_2} fans: would you swap the Trail Blazers and Buccaneers " \
                  f"for the Diamondbacks?"
    # however long the names, the claim keeps some of the numbers under it
    for angle in ("split", "flip", "closing", "closing late", "comeback", "history rare"):
        for n in range(6):
            assert len(hooks.h2h_hook(H2H[angle], GAME, n).splitlines()) >= 3, (angle, n)


def test_a_city_ending_in_s_takes_a_bare_apostrophe():
    angle = h2h("meetings", won_a=1, won_b=4, games=5)
    angle["facts"] = {**angle["facts"], "city_a": "Los Angeles", "city_b": "Las Vegas"}
    assert hooks.h2h_title(angle) == "Las Vegas' teams are 4-1 against Los Angeles' this year"


CHICAGO = {**finding("streak", "hot"),
           "headline": "Chicago's teams have won 9 straight — their longest since May 8, 2026",
           "streak": {"type": "W", "length": 9, "record": False, "prior_best": 11,
                      "teams": [{"nickname": "Bulls", "games": 4},
                                {"nickname": "Blackhawks", "games": 4},
                                {"nickname": "Bears", "games": 1}]}}


def test_a_streak_post_says_who_won_them_what_is_at_stake_and_asks_about_the_next():
    text = hooks.record_hook(CHICAGO, 0)
    assert text.splitlines() == [
        CHICAGO["headline"],
        "The wins: Bulls 4, Blackhawks 4, Bears 1.",
        "Three more wins and it's the longest since records began in 2010.",
        "Who makes it 10?",
    ]


def test_a_streak_one_short_of_the_record_counts_one_win():
    close = {**CHICAGO, "streak": {**CHICAGO["streak"], "length": 11}}
    assert "One more win and it's the longest" in hooks.record_hook(close, 0)


def test_a_one_team_run_and_a_far_off_record_say_so_plainly():
    run = {"type": "L", "length": 7, "record": False, "prior_best": 19,
           "teams": [{"nickname": "Ravens", "games": 7}]}
    text = hooks.record_hook({**finding("streak"), "streak": run}, 0)
    assert "All 7 by the Ravens." in text
    assert "Their longest since 2010: 19." in text


def test_a_streak_too_long_to_say_in_full_keeps_the_teams_and_the_question():
    text = hooks.record_hook(FINDINGS[0], 0)
    assert "Timberwolves 6" in text and text.endswith("?")
