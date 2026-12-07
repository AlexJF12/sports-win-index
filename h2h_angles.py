#!/usr/bin/env python3
"""
What is worth saying about two cities side by side.

A head-to-head that only says who is ahead tells a reader what the standings
already told them: the city in 3rd has had a better year than the city in
13th, and asking "whose year would you rather have?" has one answer. So the
post leads with what the standings hide, and every pair is tested for it:

    comeback   the city ahead was far behind not long ago and has only just
               gone past
    closing    the city behind has wiped out most of a big lead, and at this
               month's pace goes past soon
    level      after hundreds of games, one more win by the city behind would
               swap them
    leagues    team for team, the city behind wins as many matchups as the
               city ahead, or the whole lead is one league
    history    the city ahead is usually the one behind on this date
    meetings   the city behind has won most of the games between them this year

Each angle comes back with the numbers it rests on and a score for how much
it overturns what the standings suggest. A deficit of 80 that has been turned
around is a bigger story than one of 25; a split decision between 2nd and
14th is a bigger story than one between 2nd and 3rd. h2h_post() in
post_types.py runs every angle on every pair whose teams just played, takes
the strongest, and leaves the day to another post type when none of them is
any good. The words are in hooks.py.

A is always the city ahead on the year and B the city behind, and every gap is
A minus B on the weighted index.
"""

import calendar
from datetime import date, timedelta

from aggregate_cities import LEAGUE_WEIGHT
from fandom_analysis import FIRST_YEAR, group_games, tally

LEAGUES = ("mlb", "nba", "nhl", "nfl")
SPORT = {"mlb": "baseball", "nba": "basketball", "nhl": "hockey", "nfl": "football"}

MIN_GAMES = 40       # each city's games this year before any angle is worth a post
WINDOW = 120         # days back a peak or a deficit still belongs to this story
PACE_DAYS = 30       # "this month's pace"
FRESH_PASS = 21      # a lead taken within this many days is still news
MIN_SWING = 25       # a lead or deficit smaller than this was never much of one
ERASED = 0.4         # share of a lead the city behind has to have wiped out
PASS_HORIZON = 45    # a pass date further off than this is not a projection
MIN_SPLIT_GAP = 15   # a split decision only counts when the totals say otherwise
MIN_MEETINGS = 4
MIN_HISTORY = 6      # past years needed before "rare" means anything
RARE = 0.25          # ahead in at most this share of past years is rare


def ymd(day: date) -> str:
    return day.strftime("%Y%m%d")


def season_games(by_team: dict, group: dict, ref: date) -> list:
    return group_games(by_team, group, f"{ref.year}0101", ymd(ref))


def daily_gap(games_a: list, games_b: list, ref: date) -> list:
    """[(day, A minus B at the end of that day)] for every day from January 1."""
    moves = {}
    for games, sign in ((games_a, 1), (games_b, -1)):
        for g in games:
            moves[g["date"]] = moves.get(g["date"], 0.0) + sign * g["weighted"]
    out, gap, day = [], 0.0, date(ref.year, 1, 1)
    while day <= ref:
        gap += moves.get(ymd(day), 0.0)
        out.append((day, round(gap, 4)))
        day += timedelta(days=1)
    return out


def gap_on(series: list, day: date) -> float:
    for d, gap in reversed(series):
        if d <= day:
            return gap
    return 0.0


def by_league(games: list) -> dict:
    """league -> {nickname, w, l, t, weighted} for one group's games."""
    out = {}
    for g in games:
        row = out.setdefault(g["league"], {"league": g["league"], "nickname": g["nickname"],
                                           "w": 0, "l": 0, "t": 0, "weighted": 0.0})
        row[{"W": "w", "L": "l", "T": "t"}[g["result"]]] += 1
        row["weighted"] = round(row["weighted"] + g["weighted"], 4)
    return out


def since(games: list, day: date) -> dict:
    """The record from the day after `day` on."""
    return tally([g for g in games if g["date"] > ymd(day)])


def same_date(year: int, ref: date) -> str:
    """ref's month and day in another year; February 29 becomes the 28th."""
    day = min(ref.day, calendar.monthrange(year, ref.month)[1])
    return f"{year}{ref.month:02d}{day:02d}"


def facts(by_team: dict, a: dict, b: dict, ref: date, field: int) -> dict:
    """Everything the angles read, for one pair. a and b are standings rows
    (city_standings), a ahead of b."""
    ga, gb = season_games(by_team, a["group"], ref), season_games(by_team, b["group"], ref)
    return {"ref": ref, "field": field, "a": a, "b": b,
            "city_a": a["group"]["city"], "city_b": b["group"]["city"],
            "games_a": ga, "games_b": gb, "gap": round(a["weighted"] - b["weighted"], 4),
            "series": daily_gap(ga, gb, ref),
            "leagues_a": by_league(ga), "leagues_b": by_league(gb)}


# --- the angles ---------------------------------------------------------------

def comeback(f: dict, places_on=None) -> dict | None:
    """A was far behind B inside the last four months and has only just passed.

    The deficit says how far back A was on the index; the places say how it
    looked to anyone reading the standings, and a pass from 33rd to 16th past
    a city that was 12th is a bigger story than a shuffle at the foot of the
    table. `places_on(day)` gives {city: place} on an earlier day.
    """
    series, ref = f["series"], f["ref"]
    behind = [d for d, gap in series if gap < 0]
    if not behind:
        return None
    took = behind[-1] + timedelta(days=1)          # the first day of A's lead
    if (ref - took).days > FRESH_PASS:
        return None
    window = [(d, gap) for d, gap in series if ref - timedelta(days=WINDOW) <= d < took]
    if not window:
        return None
    low_day, low = min(window, key=lambda t: t[1])
    if -low < MIN_SWING:
        return None
    then, swing = None, 0
    if places_on:
        on = places_on(low_day)
        pair = (on.get(f["city_a"]), on.get(f["city_b"]))
        # the city ahead then has to be the one that was ahead on the index,
        # or the places say something the chart doesn't
        if None not in pair and pair[1] < pair[0]:
            then = pair
            swing = (pair[0] - pair[1]) + (f["b"]["place"] - f["a"]["place"])
    score = 0.5 + 0.2 * min(1.0, -low / 80) + 0.2 * min(1.0, swing / 20)
    return {"angle": "comeback", "score": round(score, 3), "chart": "year",
            "low_day": low_day, "deficit": round(-low, 1), "took": took,
            "then": then, "swing": swing,
            "since_a": since(f["games_a"], low_day), "since_b": since(f["games_b"], low_day)}


def closing(f: dict) -> dict | None:
    """B has wiped out much of a big lead, and at this month's pace goes past."""
    series, ref, gap = f["series"], f["ref"], f["gap"]
    window = [(d, g) for d, g in series[:-1] if d >= ref - timedelta(days=WINDOW)]
    if not window:
        return None
    peak_day, peak = max(window, key=lambda t: t[1])
    if peak < MIN_SWING or gap <= 0 or (peak - gap) / peak < ERASED:
        return None
    share = (peak - gap) / peak
    gained = gap_on(series, ref - timedelta(days=PACE_DAYS)) - gap
    pass_day = None
    if gained > 0:
        days = gap / (gained / PACE_DAYS)
        if days <= PASS_HORIZON:
            pass_day = ref + timedelta(days=max(1, round(days)))
    score = 0.4 + 0.3 * share + (0.15 if pass_day else 0.0)
    return {"angle": "closing", "score": round(min(score, 0.9), 3), "chart": "year",
            "peak_day": peak_day, "peak": round(peak, 1), "share": round(share, 3),
            "pass_day": pass_day, "pace": round(gained / PACE_DAYS, 4) if gained > 0 else None,
            "since_a": since(f["games_a"], peak_day), "since_b": since(f["games_b"], peak_day)}


def level(f: dict) -> dict | None:
    """One more win by one of B's teams would put B ahead."""
    swing = [row for row in f["leagues_b"].values()
             if LEAGUE_WEIGHT[row["league"]] > f["gap"]]
    if not swing or min(len(f["games_a"]), len(f["games_b"])) < 2 * MIN_GAMES:
        return None
    # the team whose single win does it with least to spare, so a one-win gap
    # is not credited to the Lions when a Tigers win would do
    team = min(swing, key=lambda row: LEAGUE_WEIGHT[row["league"]])
    every = len(swing) == len(f["leagues_b"])
    return {"angle": "level", "score": 0.5, "chart": "year",
            "team": team["nickname"], "any": every}


def leagues(f: dict) -> dict | None:
    """Team for team: who wins each league both cities play in."""
    la, lb, gap = f["leagues_a"], f["leagues_b"], f["gap"]
    shared = [lg for lg in LEAGUES if lg in la and lg in lb]
    if len(shared) < 2:
        return None
    edge = {lg: round(la[lg]["weighted"] - lb[lg]["weighted"], 4) for lg in shared}
    b_wins = [lg for lg in shared if edge[lg] < 0]
    a_wins = [lg for lg in shared if edge[lg] > 0]
    top = max(shared, key=lambda lg: edge[lg])
    without = gap - edge[top]                       # A minus B with that league out
    places = f["b"]["place"] - f["a"]["place"]
    # a league only one city plays in is no matchup, but it still moves the
    # gap: Cleveland has no hockey team, so Chicago's Blackhawks count against
    # Chicago with nothing on the other side
    alone = [(lg, la[lg]["weighted"]) for lg in la if lg not in lb] + \
            [(lg, -lb[lg]["weighted"]) for lg in lb if lg not in la]
    unmatched = max(alone, key=lambda x: x[1], default=None)
    if unmatched and (unmatched[1] < 20 or unmatched[1] < 0.25 * gap):
        unmatched = None
    base = {"angle": "leagues", "chart": "leagues", "shared": shared, "edge": edge,
            "b_wins": b_wins, "a_wins": a_wins, "top": top, "without": round(without, 1),
            "unmatched": unmatched[0] if unmatched else None,
            "rows": [(lg, la.get(lg), lb.get(lg)) for lg in LEAGUES if lg in la or lg in lb]}
    options = []
    # B ahead in more matchups, or level at 2-2; a 1-1 between two cities
    # that share two leagues says nothing
    split = len(b_wins) > len(a_wins) or (len(b_wins) == len(a_wins) and len(shared) == 4)
    if split and gap >= MIN_SPLIT_GAP:
        options.append({**base, "variant": "split",
                        "score": 0.45 + 0.1 * (len(b_wins) - len(a_wins))
                                 + 0.25 * min(1.0, places / 12)})
    if without < -10 and gap >= 30:
        options.append({**base, "variant": "flip",
                        "score": 0.4 + 0.25 * min(1.0, gap / 80)
                                 + 0.15 * min(1.0, -without / 40)})
    if gap >= 40 and edge[top] / gap >= 0.7:
        options.append({**base, "variant": "one",
                        "score": 0.3 + 0.1 * min(1.0, places / 12)})
    if not options:
        return None
    best = max(options, key=lambda o: o["score"])
    return {**best, "score": round(best["score"], 3)}


def history(f: dict, by_team: dict) -> dict | None:
    """How often A has been ahead of B on this date before, back to 2010.

    A year only counts when every team in both groups played in that city
    that year, so a city is never ranked against a version of itself that had
    no hockey team yet.
    """
    a, b, ref = f["a"]["group"], f["b"]["group"], f["ref"]
    past = []
    for year in range(FIRST_YEAR, ref.year):
        whole = [group_games(by_team, g, f"{year}0101", f"{year}1231") for g in (a, b)]
        if any({x["abbr"] for x in games} != {t["abbr"] for t in g["teams"]}
               for games, g in zip(whole, (a, b))):
            continue
        cut = same_date(year, ref)
        gap = sum(x["weighted"] for x in whole[0] if x["date"] <= cut) - \
            sum(x["weighted"] for x in whole[1] if x["date"] <= cut)
        past.append({"year": year, "gap": round(gap, 1)})
    if len(past) < MIN_HISTORY:
        return None
    ahead = [p["year"] for p in past if p["gap"] > 0]
    share = len(ahead) / len(past)
    if share > RARE:
        return None
    return {"angle": "history", "chart": "history",
            "score": round(0.45 + 0.4 * (1 - share / RARE), 3),
            "past": past, "ahead": ahead, "last": max(ahead) if ahead else None}


def meetings(f: dict) -> dict | None:
    """B's teams have won most of the games between the two this year."""
    theirs = {(t["league"], t["abbr"]) for t in f["b"]["group"]["teams"]}
    games = [g for g in f["games_a"] if (g["league"], g["opponent"]) in theirs]
    won_a = sum(g["result"] == "W" for g in games)
    won_b = sum(g["result"] == "L" for g in games)
    if len(games) < MIN_MEETINGS or won_b <= won_a:
        return None
    return {"angle": "meetings", "chart": "year",
            "score": round(0.35 + 0.4 * (won_b - won_a) / len(games), 3),
            "won_a": won_a, "won_b": won_b, "games": len(games)}


def angles(by_team: dict, a: dict, b: dict, ref: date, field: int,
           places_on=None) -> list:
    """Every angle this pair has, strongest first. `places_on(day)` gives the
    standings on an earlier day as {city: place}; without it a comeback is
    scored on the index alone."""
    f = facts(by_team, a, b, ref, field)
    if min(len(f["games_a"]), len(f["games_b"])) < MIN_GAMES:
        return []
    found = [comeback(f, places_on), closing(f), level(f), leagues(f), meetings(f)]
    # the costliest look, so only when something cheaper hasn't already
    # come back stronger than it could score
    if not any(x and x["score"] >= 0.85 for x in found):
        found.append(history(f, by_team))
    found = [{**x, "facts": f} for x in found if x]
    return sorted(found, key=lambda x: -x["score"])
