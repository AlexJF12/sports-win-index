"""Tests for h2h_angles.py — what a head-to-head can say that the standings
don't. Each angle is fed the numbers it reads, built by hand, so a test says
in a few lines what the story is and whether it counts."""

from datetime import date, timedelta

import h2h_angles
from h2h_angles import closing, comeback, history, leagues, level, meetings

REF = date(2026, 11, 15)


def row(city, place, weighted=0.0):
    return {"group": {"city": city, "name": city, "teams": []}, "place": place,
            "weighted": weighted, "w": 0, "l": 0, "t": 0}


def team(league, nickname, w, l, weighted):
    return {"league": league, "nickname": nickname, "w": w, "l": l, "t": 0,
            "weighted": weighted}


def facts(gaps=None, gap=None, place_a=1, place_b=2, leagues_a=None, leagues_b=None,
          games_a=(), games_b=()):
    """A pair's facts. `gaps` is {days before REF: A minus B}, held from each
    day to the next, from January 1 on."""
    gaps = gaps or {0: gap or 0.0}
    series, day, held = [], date(REF.year, 1, 1), 0.0
    marks = {REF - timedelta(days=back): value for back, value in gaps.items()}
    while day <= REF:
        held = marks.get(day, held)
        series.append((day, held))
        day += timedelta(days=1)
    now = series[-1][1] if gap is None else gap
    return {"ref": REF, "field": 49, "a": row("Akron", place_a), "b": row("Boise", place_b),
            "city_a": "Akron", "city_b": "Boise", "gap": now, "series": series,
            "games_a": list(games_a), "games_b": list(games_b),
            "leagues_a": leagues_a or {}, "leagues_b": leagues_b or {}}


# --- comeback -----------------------------------------------------------------

def test_a_city_that_was_far_behind_and_just_passed_is_a_comeback():
    f = facts({200: 10.0, 60: -70.0, 10: 2.0, 0: 8.0})
    found = comeback(f, lambda day: {"Akron": 30, "Boise": 12})
    assert found["deficit"] == 70.0 and found["low_day"] == REF - timedelta(days=60)
    assert found["then"] == (30, 12) and found["swing"] == 19
    assert found["took"] == REF - timedelta(days=10)


def test_a_pass_long_ago_or_a_small_deficit_is_not_a_comeback():
    assert comeback(facts({90: -70.0, 40: 8.0})) is None          # passed 40 days ago
    assert comeback(facts({60: -12.0, 5: 8.0})) is None           # never far behind
    assert comeback(facts({60: 30.0, 5: 8.0})) is None            # never behind at all


def test_climbing_past_a_city_in_the_standings_is_a_bigger_comeback():
    f = facts({60: -40.0, 5: 3.0})
    shuffle = comeback(f, lambda day: {"Akron": 44, "Boise": 42})
    climb = comeback(f, lambda day: {"Akron": 33, "Boise": 12})
    assert climb["score"] > shuffle["score"]


def test_places_that_disagree_with_the_index_are_left_out():
    # a city's best group can change between then and now; if the places
    # say Akron was ahead, they don't belong beside a chart saying it wasn't
    found = comeback(facts({60: -40.0, 5: 3.0}), lambda day: {"Akron": 5, "Boise": 9})
    assert found["then"] is None


# --- closing ------------------------------------------------------------------

def test_a_lead_mostly_wiped_out_with_a_pass_in_sight_is_closing():
    # 60 ahead on September 15, 40 a month ago, 20 today: at 20 a month the
    # rest goes in another month
    f = facts({61: 60.0, 30: 40.0, 0: 20.0})
    found = closing(f)
    assert found["peak"] == 60.0 and round(found["share"], 2) == 0.67
    assert found["pass_day"] == REF + timedelta(days=30)


def test_a_lead_still_mostly_there_is_not_closing():
    assert closing(facts({61: 60.0, 0: 45.0})) is None
    assert closing(facts({61: 20.0, 0: 5.0})) is None              # never much of a lead


def test_a_pass_too_far_off_is_not_projected():
    found = closing(facts({61: 60.0, 30: 31.0, 0: 30.0}))          # 1 point a month
    assert found and found["pass_day"] is None


# --- level --------------------------------------------------------------------

def test_one_win_away_names_the_team_whose_win_is_worth_least():
    lb = {"mlb": team("mlb", "Twins", 80, 80, 0.0), "nfl": team("nfl", "Vikings", 9, 3, 41.7)}
    found = level(facts(gap=2.0, games_a=[{}] * 90, games_b=[{}] * 90, leagues_b=lb))
    assert found["team"] == "Twins" and found["any"]
    found = level(facts(gap=5.0, games_a=[{}] * 90, games_b=[{}] * 90, leagues_b=lb))
    assert found["team"] == "Vikings" and not found["any"]
    assert level(facts(gap=9.0, games_a=[{}] * 90, games_b=[{}] * 90, leagues_b=lb)) is None


# --- leagues ------------------------------------------------------------------

CLEVELAND = {"mlb": team("mlb", "Guardians", 90, 83, 15.8),
             "nba": team("nba", "Cavaliers", 51, 36, 47.5),
             "nfl": team("nfl", "Browns", 7, 5, 13.9)}
CHICAGO = {"mlb": team("mlb", "Cubs", 89, 75, 31.5),
           "nba": team("nba", "Bulls", 23, 47, -76.0),
           "nhl": team("nhl", "Blackhawks", 27, 45, -57.0),
           "nfl": team("nfl", "Bears", 10, 4, 41.7)}


def test_the_city_behind_winning_more_matchups_is_a_split():
    f = facts(gap=136.9, place_a=11, place_b=39, leagues_a=CLEVELAND, leagues_b=CHICAGO)
    found = leagues(f)
    assert found["variant"] == "split" and found["b_wins"] == ["mlb", "nfl"]
    assert found["top"] == "nba"
    # and Chicago's Blackhawks count against it with no Cleveland team opposite
    assert found["unmatched"] == "nhl"


def test_a_lead_that_is_all_one_league_flips_without_it():
    la = {"mlb": team("mlb", "Dodgers", 103, 67, 81.1), "nba": team("nba", "Lakers", 53, 29, 76.0),
          "nhl": team("nhl", "Ducks", 40, 43, -9.5), "nfl": team("nfl", "Rams", 10, 5, 34.8)}
    lb = {"mlb": team("mlb", "Twins", 77, 85, -18.0),
          "nba": team("nba", "Timberwolves", 50, 32, 57.0),
          "nhl": team("nhl", "Wild", 46, 36, 31.7), "nfl": team("nfl", "Vikings", 9, 3, 41.7)}
    found = leagues(facts(gap=70.0, place_a=2, place_b=6, leagues_a=la, leagues_b=lb))
    assert found["variant"] == "flip" and found["top"] == "mlb"
    assert found["without"] == -29.1


def test_a_one_one_split_between_two_leagues_says_nothing():
    la = {"nhl": team("nhl", "Lightning", 45, 28, 53.8), "nfl": team("nfl", "Bucs", 4, 7, -20.9)}
    lb = {"nhl": team("nhl", "Sabres", 46, 34, 38.0), "nfl": team("nfl", "Bills", 11, 2, 62.6)}
    assert leagues(facts(gap=20.0, place_a=6, place_b=8, leagues_a=la, leagues_b=lb)) is None


def test_cities_that_share_one_league_have_no_team_for_team():
    la = {"nba": team("nba", "Spurs", 67, 25, 133.0)}
    lb = {"nba": team("nba", "Lakers", 52, 28, 76.0), "mlb": team("mlb", "Dodgers", 1, 0, 2.3)}
    assert leagues(facts(gap=50.0, leagues_a=la, leagues_b=lb)) is None


# --- meetings -----------------------------------------------------------------

def test_the_city_behind_winning_the_games_between_them_is_a_story():
    f = facts(gap=13.5)
    f["b"]["group"]["teams"] = [{"league": "nfl", "abbr": "BUF"}]
    f["games_a"] = [{"league": "nfl", "opponent": "BUF", "result": r} for r in "LLLWLW"] + \
                   [{"league": "nfl", "opponent": "MIA", "result": "W"}] * 5
    found = meetings(f)
    assert (found["won_a"], found["won_b"], found["games"]) == (2, 4, 6)
    f["games_a"] = f["games_a"][:3]                                # too few to mean much
    assert meetings(f) is None


# --- history ------------------------------------------------------------------

def test_a_city_almost_never_ahead_on_this_date_is_history():
    # 2016-2025: Boise's team wins every September game and Akron's loses;
    # 2026 it is the other way round
    groups = {c: {"name": c, "city": c, "teams": [{"league": "nba", "abbr": abbr,
                                                   "nickname": abbr}]}
              for c, abbr in (("Akron", "AKR"), ("Boise", "BOI"))}
    by_team = {("nba", "AKR"): [], ("nba", "BOI"): []}
    for year in range(2016, 2027):
        for day in range(1, 29):
            stamp = f"{year}09{day:02d}"
            flip = year == 2026
            by_team[("nba", "AKR")].append({"date": stamp, "game_id": stamp + "a",
                                            "home_team": "AKR", "away_team": "OUT",
                                            "winner": "AKR" if flip else "OUT"})
            by_team[("nba", "BOI")].append({"date": stamp, "game_id": stamp + "b",
                                            "home_team": "BOI", "away_team": "OUT",
                                            "winner": "OUT" if flip else "BOI"})
    f = facts(gap=100.0)
    f["a"]["group"], f["b"]["group"] = groups["Akron"], groups["Boise"]
    found = history(f, by_team)
    assert found["ahead"] == [] and len(found["past"]) == 10 and found["last"] is None
    assert found["score"] == 0.85


def test_angles_need_a_season_under_them():
    groups = [{"name": c, "city": c, "teams": [{"league": "nba", "abbr": c[:3].upper(),
                                                "nickname": c}]} for c in ("Akron", "Boise")]
    by_team = {("nba", "AKR"): [{"date": "20261101", "game_id": "1", "home_team": "AKR",
                                 "away_team": "BOI", "winner": "AKR"}]}
    by_team[("nba", "BOI")] = by_team[("nba", "AKR")]
    a, b = ({"group": g, "place": n, "weighted": 0.0} for n, g in enumerate(groups, 1))
    assert h2h_angles.angles(by_team, a, b, REF, 2) == []
