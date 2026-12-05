#!/usr/bin/env python3
"""
Render the daily fandom-spotlight findings as social-ready PNGs.

Reads content/YYYY-MM-DD/findings.json (written by fandom_analysis.py) and
produces three charts per finding, next to the JSON. Every finding gets the
race and teams charts; the middle one depends on what the detector found:

    <slug>_race.png     cumulative weighted index this month, all 88 groups as
                        a gray field with the featured group highlighted
    <slug>_teams.png    per-team weighted contribution, full month vs the last
                        7 days — the image that explains what happened this week

    <slug>_history.png  (month) the group's month-to-date weighted index for
                        every month on record — or every July on record when
                        the calendar lane won — current month highlighted
    <slug>_timeline.png (streak) who won each game of the run: a lane per team,
                        a tile per game with the opponent and the score
                        (turnaround) game by game, result-colored, with the
                        last-7-day flip picked out
    <slug>_bump.png     (climb) place in the year-to-date standings over the
                        last 30 days, featured group against the field

Charts are plotnine (grammar of graphics), 1600x900 at 2x, light surface.

Usage:
    python render_content.py                 # newest folder under content/
    python render_content.py --date 2026-07-16
"""

import argparse
import json
import logging
import os
import textwrap
from datetime import datetime

import pandas as pd
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from plotnine import (aes, annotate, coord_flip, element_blank, expand_limits,
                      geom_col, geom_hline, geom_line, geom_point, geom_rect,
                      geom_segment, geom_step, geom_text, geom_vline, ggplot,
                      labs, position_dodge, scale_color_manual,
                      scale_fill_manual, scale_size_manual, scale_x_continuous,
                      scale_x_date, scale_y_continuous, scale_y_reverse, theme)

from chart_theme import (BASELINE, CAPTION, COLD, FIELD, GRID, HOT, INK, INK_2,
                         MONTH_STARTS, MONTH_TICKS, MUTED, SURFACE, clear_of,
                         field_alpha, spotlight_theme, spread_labels)
from fandom_analysis import pretty_month, run_teams, run_word

# the caption a run chart carries instead of the weighted-index key: it shows
# no weighted number, and how a run is counted is the thing a reader asks
RUN_CAPTION = {kind: f"a run is every game by every team in the city group, in the "
                     f"order played · one {ends} by any of them ends it"
               for kind, ends in (("W", "loss"), ("L", "win"))}

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

CONTENT_DIR = os.path.join("content", "weekly")

TITLE_WRAP = 58      # characters before the title wraps to a second line
SUBTITLE_WRAP = 84


def accent(finding):
    return HOT if finding["direction"] == "hot" else COLD


def titles(finding, path, subtitle, title=None):
    """Wrap a chart's title and subtitle so neither runs off the canvas.

    The lead chart — the finding's first image, the one the blog opens on and
    the social card uses — carries the headline; every other chart takes the
    title it passes, saying what *it* adds ("Who's sinking Los Angeles"). A
    finding renders two or three charts, and stacked on the blog the same
    sentence three times reads like a machine wrote the page. Which chart
    leads is IMAGES' order in fandom_analysis, and that order puts the chart
    that proves the headline first: "worst November on record" sits on the
    history chart, not on a race where five cities are lower this month.
    Every subtitle names the group, so a chart lifted out on its own still
    stands up.
    """
    lead = os.path.basename(path) == finding["images"][0]
    return {"title": textwrap.fill(finding["headline"] if lead or not title else title,
                                   TITLE_WRAP),
            "subtitle": textwrap.fill(subtitle, SUBTITLE_WRAP)}


def month_name(data):
    return pretty_month(data["month"])


def render_race(data, finding, path):
    """Featured group vs the field: cumulative weighted index this month."""
    days = data["race"]["days"]
    rows = []
    for name, series in data["race"]["series"].items():
        for d, v in zip(days, series):
            rows.append({"name": name, "day": d, "cum": v,
                         "featured": name == finding["name"]})
    df = pd.DataFrame(rows)
    field, feat = df[~df["featured"]], df[df["featured"]]
    end = feat[feat["day"] == days[-1]].iloc[0]

    p = (
        ggplot()
        + geom_hline(yintercept=0, color=BASELINE, size=0.4)
        + geom_line(field, aes("day", "cum", group="name"),
                    color=FIELD, size=0.4, alpha=0.45)
        + geom_line(feat, aes("day", "cum"), color=accent(finding), size=1.4,
                    lineend="round")
        + geom_point(feat[feat["day"] == days[-1]], aes("day", "cum"),
                     color=accent(finding), size=2.5, stroke=0.7, fill=accent(finding))
        + annotate("text", x=end["day"] + 0.4, y=end["cum"],
                   label=f"{end['cum']:+.1f}", ha="left", va="center",
                   color=INK, size=10, fontweight="bold")
        + scale_x_continuous(breaks=[d for d in days if d % 7 == 1],
                             expand=(0.01, 0, 0.06, 1.2))
        + labs(**titles(finding, path, f"{finding['label']} vs every other city group — "
                                       f"cumulative weighted index, {month_name(data)}",
                        f"Where {finding['city']} sits in the field this "
                        f"{month_name(data).split(' ')[0]}"),
               x=f"day of {month_name(data).split(' ')[0]}",
               caption=CAPTION)
        + spotlight_theme()
        + theme(axis_title_y=element_blank())
    )
    p.save(path, verbose=False)


def render_history(data, finding, path):
    """The comparison set behind the headline, current month highlighted: every
    month on record, or — when the calendar lane won — only this calendar
    month across years (July vs past Julys)."""
    hist = pd.DataFrame(finding["history"])
    calendar_only = finding.get("basis") == "calendar"
    if calendar_only:
        hist = hist[hist["calendar_month"] == int(data["month"].split("-")[1])]
    hist["when"] = pd.to_datetime(hist["month"] + "-01")
    hist["current"] = False
    cur = pd.DataFrame([{
        "month": data["month"],
        "when": pd.to_datetime(data["month"] + "-01"),
        "weighted": finding["month_totals"]["weighted"],
        "current": True,
    }])
    df = pd.concat([hist[["month", "when", "weighted", "current"]], cur])
    df["sign"] = df["weighted"].map(lambda v: "up" if v >= 0 else "down")
    ac = accent(finding)
    past, current = df[~df["current"]], df[df["current"]]
    if calendar_only:
        # a handful of same-month years: lollipops (stem + dot), year ticks
        month_word = month_name(data).split(" ")[0]
        first = min(hist["month"])[:4]
        title = f"Every {month_word} {finding['city']} has had since {first}"
        subtitle = (f"{finding['label']} — weighted index through day "
                    f"{data['cutoff_day']} of every {month_word} since {first}")
        # multiplicative room on the right: an additive pad measured in days
        # is a rounding error once the window is a decade wide, and the
        # current month's value label sits out there
        x_scale = scale_x_date(breaks=sorted(df["when"]), date_labels="%Y",
                               expand=(0.08, 0, 0.10, 0))
        layers = [
            geom_segment(past, aes(x="when", xend="when", y=0, yend="weighted",
                                   color="sign"), size=2.0, alpha=0.35),
            geom_point(past, aes("when", "weighted", color="sign"),
                       size=3.5, alpha=0.35),
            geom_segment(current, aes(x="when", xend="when", y=0, yend="weighted"),
                         color=ac, size=2.4),
            geom_point(current, aes("when", "weighted"), color=ac, size=5),
        ]
    else:
        first = min(hist["month"])[:4]
        title = f"Every month {finding['city']} has had since {first}"
        subtitle = (f"{finding['label']} — weighted index through day "
                    f"{data['cutoff_day']} of every month since {first}")
        # "%b %Y" every six months collides into unreadable overprints once
        # the window passes a few years; past that the year alone is enough
        years = sorted(df["when"].dt.year.unique())
        if len(years) > 4:
            # explicit January ticks, and only for years on the chart: with
            # the whole record on it, the room kept for the value label is
            # over a year wide, and automatic breaks labelled years to come
            ticks = {"breaks": [pd.Timestamp(f"{y}-01-01") for y in years],
                     "date_labels": "%Y"}
        else:
            ticks = {"date_breaks": "6 months", "date_labels": "%b %Y"}
        x_scale = scale_x_date(expand=(0.02, 0, 0.10, 0), **ticks)
        layers = [
            geom_segment(past, aes(x="when", xend="when", y=0, yend="weighted",
                                   color="sign"), size=1.6, alpha=0.35,
                         lineend="round"),
            geom_segment(current, aes(x="when", xend="when", y=0, yend="weighted"),
                         color=ac, size=2.2, lineend="round"),
            geom_point(current, aes("when", "weighted"), color=ac, size=3),
        ]

    p = ggplot(df, aes("when", "weighted")) + geom_hline(yintercept=0, color=BASELINE, size=0.4)
    for layer in layers:
        p = p + layer
    p = (
        p
        + annotate("text", x=cur["when"].iloc[0], y=cur["weighted"].iloc[0],
                   label=f"  {cur['weighted'].iloc[0]:+.1f}", ha="left",
                   va="bottom" if cur["weighted"].iloc[0] >= 0 else "top",
                   color=INK, size=10, fontweight="bold")
        + scale_color_manual(values={"up": HOT, "down": COLD}, guide=None)
        + x_scale
        + expand_limits(y=[v * 1.15 for v in (df["weighted"].min(), df["weighted"].max())])
        + labs(**titles(finding, path, subtitle, title), caption=CAPTION)
        + spotlight_theme()
        + theme(axis_title_x=element_blank(), axis_title_y=element_blank())
    )
    p.save(path, verbose=False)


def render_teams(data, finding, path):
    """Who did it: per-team weighted contribution, month vs last 7 days."""
    rows = []
    for t in finding["per_team"]:
        # "last 7 days" is the true week, so early in a month a team can
        # have games in it and none in the month yet
        if not t["month"]["games"] and not t["week"]["games"]:
            continue
        team_label = f"{t['nickname']} ({t['month']['w']}-{t['month']['l']})"
        rows.append({"team": team_label, "period": "Full month",
                     "weighted": t["month"]["weighted"]})
        rows.append({"team": team_label, "period": "Last 7 days",
                     "weighted": t["week"]["weighted"]})
    if not rows:        # every team is between seasons: nothing to draw
        log.warning("%s: no games this month, skipping the teams chart",
                    finding["slug"])
        return
    df = pd.DataFrame(rows)
    # keep group order: biggest absolute month contribution at the top after flip
    order = (df[df["period"] == "Full month"]
             .sort_values("weighted", key=abs)["team"].tolist())
    df["team"] = pd.Categorical(df["team"], categories=order)
    df["period"] = pd.Categorical(df["period"], categories=["Full month", "Last 7 days"])
    labels = df.copy()
    labels["ha"] = labels["weighted"].map(lambda v: "left" if v >= 0 else "right")
    pad = max(df["weighted"].abs().max(), 1) * 0.03
    labels["y"] = labels["weighted"] + labels["weighted"].map(
        lambda v: pad if v >= 0 else -pad)

    title = (f"Who's carrying {finding['city']}" if finding["direction"] == "hot"
             else f"Who's sinking {finding['city']}")
    # thin marks even when few teams are in season (July = MLB only)
    n_teams = df["team"].nunique()
    bar_w = {1: 0.16, 2: 0.3}.get(n_teams, 0.4)
    p = (
        ggplot(df, aes("team", "weighted", fill="period"))
        + geom_hline(yintercept=0, color=BASELINE, size=0.4)
        + geom_col(position=position_dodge(width=bar_w * 2.4), width=bar_w)
        + geom_text(labels, aes("team", "y", label="weighted.map(lambda v: f'{v:+.1f}')",
                                ha="ha", group="period"),
                    position=position_dodge(width=bar_w * 2.4), color=INK_2, size=8)
        + scale_fill_manual(values={"Full month": accent(finding),
                                    "Last 7 days": BASELINE})
        + expand_limits(y=[v * 1.18 for v in (min(df["weighted"].min(), 0),
                                              max(df["weighted"].max(), 0))])
        + coord_flip()
        + labs(title=textwrap.fill(title, TITLE_WRAP),
               subtitle=textwrap.fill(f"{finding['label']} — weighted contribution, "
                                      f"{month_name(data)}", SUBTITLE_WRAP),
               caption=CAPTION)
        + spotlight_theme()
        + theme(panel_grid_major_y=element_blank(),
                axis_title_x=element_blank(), axis_title_y=element_blank())
    )
    p.save(path, verbose=False)


STREAK_TEXT = {"W": "win", "L": "loss", "T": "tie"}
CHART_W = 7.6           # inches of the 8in canvas the lanes and their names get
NAME_PT, DATE_PT, HEAD_PT = 12, 7.5, 11


def text_inches(text, size, weight="normal"):
    """How wide a label prints, so the layout can make room for the longest
    team name rather than guess at it ("Timberwolves" is twice "Bears")."""
    # plotnine draws in the generic sans-serif whatever matplotlibrc prefers,
    # so measure in that and not in rcParams' first choice
    path = TextPath((0, 0), text, size=size,
                    prop=FontProperties(family="sans-serif", weight=weight))
    return path.get_extents().width / 72


def short_date(yyyymmdd):
    d = datetime.strptime(yyyymmdd, "%Y%m%d")
    return f"{d.strftime('%b')} {d.day}"


def matchup(game):
    """"vs CLE" at home, "@ CLE" away — the box-score convention."""
    return f"{'vs' if game.get('home') else '@'} {game['opponent']}"


TILE_PT = (8.5, 7.5, 6.5)


def tile_text(games, tile_in):
    """What the tiles can say at this width: (top lines, score lines or None,
    type size). The matchup over the score where every tile fits them, then
    the bare opponent over the score, then either without it, then nothing —
    measured, because "@ WPG" and "vs NY" are not the same width and a word
    cut by its tile reads as a bug."""
    room = tile_in - 0.05
    def fits(texts, size, weight="normal"):
        return all(text_inches(t, size, weight) <= room for t in texts if t)
    full = [matchup(g) for g in games]
    bare = [g["opponent"] for g in games]
    scores = [g.get("score") or "" for g in games]
    # the score is worth more than the "vs"/"@", and both are worth more than
    # the last point of type size
    for top, with_score, sizes in ((full, True, TILE_PT[:2]), (bare, True, TILE_PT[:2]),
                                   (full, False, TILE_PT[:2]), (bare, False, TILE_PT)):
        for size in sizes:
            if fits(top, size, "bold") and (not with_score or fits(scores, size - 1)):
                return top, scores if with_score else None, size
    return None, None, TILE_PT[-1]


def keep_apart(items, col_in, gap=0.08):
    """The labels of one row that fit side by side: items are (x, label,
    width in inches) in priority order, and each is kept only if it clears
    every label already kept. A 29-game run has 29 game numbers and room for
    six; this keeps the ones a reader counts by."""
    kept = []
    for x, label, width in items:
        if all(abs(x - kx) * col_in >= (width + kw) / 2 + gap for kx, _, kw in kept):
            kept.append((x, label, width))
    return kept


def game_counts(n, fixed, size, col_in):
    """The game numbers over the columns: every one when they fit, else an
    even step — every 2nd, 5th or 10th, like an axis — and the last game
    too when it clears its neighbours. `fixed` are the labels in the same
    row that always print ("{n+1}?", "last loss")."""
    def item(x):
        return (x, str(x), text_inches(str(x), size, "bold"))
    for k in (1, 2, 5, 10, 20):
        steps = list(range(k, n + 1, k)) + ([1] if k >= 5 else [])
        kept = keep_apart(fixed + [item(x) for x in steps], col_in)
        if len(kept) == len(fixed) + len(steps):
            break
    kept = keep_apart(kept + [item(n)], col_in)
    return sorted(x for x, _, _ in kept if 1 <= x <= n)


def render_streak(data, finding, path):
    """Who won each game of the run: one lane per team, one tile per game in
    the order they were played.

    A group's streak is every team's games interleaved — "Chicago has won 9
    straight" is the Bulls, the Blackhawks and the Bears taking turns — and
    the step chart this replaced drew all nine as the same blue dot on a
    weighted-index axis nobody outside the site can read. Teams here are told
    apart by position (their own lane, named at the left) rather than by
    color, so blue still means a win and red a loss, as on every other chart.
    Each tile carries the opponent and the score, the first thing a fan looks
    for. The game that ended the run before this one opens the chart, so the
    run has a start; a dashed column closes it, because the next game is the
    question the post asks.
    """
    s = finding["streak"]
    run = [g for g in finding["timeline"] if g["phase"] == "streak"]
    lead_in = [g for g in finding["timeline"] if g["phase"] != "streak"][-1:]
    ac = accent(finding)
    teams = s.get("teams") or run_teams(run)
    order = [t["nickname"] for t in teams]
    order += [g["nickname"] for g in lead_in if g["nickname"] not in order]
    lane = {nick: -i for i, nick in enumerate(order)}
    n, rows = len(run), len(order)

    # columns: the lead-in at 0, the run at 1..n, the next game at n + 1.
    # The row labels sit left of the lead-in and need real inches, so the
    # left limit is solved for the width the longest name takes.
    # The right edge keeps room for half the "{n+1}?" over the last column,
    # which on a long run is wider than the column it heads.
    label_in = 0.3 + max(text_inches(nick, NAME_PT, "bold") for nick in order)
    a = label_in / CHART_W
    right, head_pt = n + 1.55, HEAD_PT
    for _ in range(3):
        left = (-0.55 - a * right) / (1 - a)
        col_in = CHART_W / (right - left)    # inches per column
        head_pt = HEAD_PT if col_in >= 0.4 else HEAD_PT - 2
        next_w = text_inches(f"{n + 1}?", head_pt, "bold")
        right = n + 1 + max(0.55, (next_w / 2 + 0.04) / col_in)
    half_w, half_h = 0.44, 0.38
    top, bottom, tile_pt = tile_text(lead_in + run, 2 * half_w * col_in)
    show_text, show_score = top is not None, bottom is not None

    cells = []
    for x, game in enumerate(lead_in + run, start=0 if lead_in else 1):
        cells.append({**game, "x": x, "y": lane[game["nickname"]],
                      "streak": game["phase"] == "streak"})
    df = pd.DataFrame(cells)
    df["xmin"], df["xmax"] = df["x"] - half_w, df["x"] + half_w
    df["ymin"], df["ymax"] = df["y"] - half_h, df["y"] + half_h
    df["top"] = top if show_text else ""
    df["bottom"] = bottom if show_score else ""
    wins, before = df[df["streak"]], df[~df["streak"]]
    text_y = 0.13 if show_score else 0.0

    lanes = pd.DataFrame([{"y": lane[nick], "xmin": 0.5, "xmax": n + 0.5} for nick in order])
    names = pd.DataFrame([{"y": lane[nick], "label": nick} for nick in order])
    counts = {t["nickname"]: t["games"] for t in teams}
    word = STREAK_TEXT[s["type"]]
    tallies = pd.DataFrame([{"y": lane[nick],
                             "label": (f"{counts[nick]} {word}{'es' if word == 'loss' else 's'}"
                                       if counts.get(nick, 0) != 1 else f"1 {word}")
                             if nick in counts else "none in the run"}
                            for nick in order])
    top_y, bottom_y = 0.0, -(rows - 1)
    # the counter over the columns: "{n+1}?" and the lead-in's "last loss"
    # always, then as many game numbers as fit beside them
    ends = STREAK_TEXT[before.iloc[0]["result"]] if not before.empty else ""
    lead_label = f"last{' ' if col_in >= 0.6 else chr(10)}{ends}"
    lead_w = max(text_inches(part, DATE_PT) for part in lead_label.split("\n"))
    fixed = [(n + 1, f"{n + 1}?", next_w)] + ([(0, lead_label, lead_w)] if ends else [])
    heads = pd.DataFrame([{"x": x, "label": str(x)}
                          for x in game_counts(n, fixed, head_pt, col_in)],
                         columns=["x", "label"])
    # dates once per day, under the middle of that day's games — and on a long
    # run, only as many as fit side by side without printing into each other
    days = (df.groupby("date", sort=True)["x"].mean().reset_index()
              .assign(label=lambda d: d["date"].map(short_date)))
    days = pd.DataFrame(
        [{"x": x, "label": label} for x, label, _ in keep_apart(
            [(n + 1, "next", text_inches("next", DATE_PT))]
            + [(x, label, text_inches(label, DATE_PT))
               for x, label in zip(days["x"], days["label"])], col_in, gap=0.15)
         if label != "next"],
        columns=["x", "label"])

    p = (
        ggplot()
        + geom_rect(lanes, aes(xmin="xmin", xmax="xmax", ymin="y - 0.44", ymax="y + 0.44"),
                    fill=GRID, alpha=0.35, color=None)
        + geom_rect(wins, aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
                    fill=ac, color=None)
        + geom_text(heads, aes("x", top_y + 0.72, label="label"), color=INK,
                    size=head_pt, fontweight="bold", va="center")
        + geom_text(days, aes("x", bottom_y - 0.7, label="label"), color=MUTED,
                    size=DATE_PT, va="center")
        + geom_text(names, aes(left + 0.15 * (right - left) / CHART_W, "y + 0.12",
                               label="label"),
                    color=INK, size=NAME_PT, fontweight="bold", ha="left", va="center")
        + geom_text(tallies, aes(left + 0.15 * (right - left) / CHART_W, "y - 0.2",
                                 label="label"),
                    color=MUTED, size=9, ha="left", va="center")
        # the next game: the column the post's question is about
        + annotate("rect", xmin=n + 1 - half_w, xmax=n + 1 + half_w,
                   ymin=bottom_y - half_h, ymax=top_y + half_h, fill=SURFACE,
                   color=ac, linetype="dashed", size=0.6)
        + annotate("text", x=n + 1, y=top_y + 0.72, label=f"{n + 1}?", color=INK,
                   size=head_pt, fontweight="bold", va="center")
        + annotate("text", x=n + 1, y=bottom_y - 0.7, label="next", color=MUTED,
                   size=7.5, va="center")
    )
    if show_text:
        p = p + geom_text(wins, aes("x", f"y + {text_y}", label="top"), color=SURFACE,
                          size=tile_pt, fontweight="bold", va="center")
    if show_score:
        p = p + geom_text(wins, aes("x", "y - 0.16", label="bottom"), color=SURFACE,
                          size=tile_pt - 1, va="center")
    if not before.empty:
        g = before.iloc[0]
        ring = {"W": HOT, "L": COLD}.get(g["result"], MUTED)
        p = (p
             + geom_rect(before, aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
                         fill=SURFACE, color=ring, size=0.8)
             + geom_text(before, aes("x", f"y + {text_y}", label="top"),
                         color=INK_2, size=tile_pt, fontweight="bold", va="center")
             + annotate("text", x=0, y=top_y + 0.72,
                        label=lead_label, color=MUTED, size=DATE_PT, va="center")
             + geom_segment(aes(x=0.5, xend=0.5, y=bottom_y - half_h - 0.05,
                                yend=top_y + half_h + 0.05),
                            color=BASELINE, size=0.5))
        if show_score:
            p = p + geom_text(before, aes("x", "y - 0.16", label="bottom"), color=INK_2,
                              size=tile_pt - 1, va="center")

    # a one-team run would otherwise stretch its single lane to the full
    # height; keep every lane the height of a three-lane chart's
    spare = max(0, 3 - rows) / 2
    p = (
        p
        + scale_x_continuous(limits=(left, right), expand=(0, 0))
        + scale_y_continuous(limits=(bottom_y - 1.0 - spare, top_y + 1.0 + spare),
                             expand=(0, 0))
        + labs(**titles(finding, path, f"{finding['label']} — every "
                                       f"{'win' if s['type'] == 'W' else 'loss'} "
                                       f"in order, with the score",
                        f"Who won each game of {finding['city']}'s run"
                        if s["type"] == "W" else
                        f"Who lost each game of {finding['city']}'s run"),
               caption=RUN_CAPTION[s["type"]])
        + spotlight_theme()
        + theme(axis_title=element_blank(), axis_text=element_blank(),
                panel_grid_major=element_blank())
    )
    p.save(path, verbose=False)


def render_timeline(data, finding, path):
    """Game by game: cumulative weighted index with result-colored points, the
    story's phase (the streak, or this week's flip) picked out from the rest.
    A streak gets its own chart (render_streak): who won each game."""
    if finding["kind"] == "streak" and finding.get("streak"):
        return render_streak(data, finding, path)
    games = finding["timeline"]
    lead = "streak" if finding["kind"] == "streak" else "late"
    df = pd.DataFrame([{**g, "n": i + 1} for i, g in enumerate(games)])
    df["cum"] = df["weighted"].cumsum().round(3)
    df["lead"] = df["phase"] == lead
    df["outcome"] = df["result"].map({"W": "Win", "L": "Loss", "T": "Tie"})
    ac = accent(finding)
    lead_df, rest_df = df[df["lead"]], df[~df["lead"]]
    # the phase line must connect to the preceding game, or it floats
    if not rest_df.empty and not lead_df.empty:
        lead_df = pd.concat([rest_df.tail(1), lead_df])

    if finding["kind"] == "streak":
        s = finding["streak"]
        word = run_word(s["type"])
        title = f"Where the run sits in {finding['city']}'s season"
        subtitle = (f"{finding['label']} — last {len(df)} games; the "
                    f"{s['length']} straight {word} in color")
    else:
        t = finding["turnaround"]
        title = f"The week that turned {finding['city']}'s month"
        subtitle = (f"{finding['label']} — every game this month; the last 7 "
                    f"days ({t['late']['w']}-{t['late']['l']}) in color")

    p = (
        ggplot()
        + geom_hline(yintercept=0, color=BASELINE, size=0.4)
        + geom_step(rest_df, aes("n", "cum"), color=FIELD, size=1.0)
        + geom_step(lead_df, aes("n", "cum"), color=ac, size=1.6)
        + geom_point(df, aes("n", "cum", color="outcome", size="lead"), stroke=0)
        + geom_text(df.tail(1), aes("n", "cum", label="cum.map(lambda v: f'{v:+.1f}')"),
                    nudge_x=0.5, ha="left", va="center", color=INK, size=10,
                    fontweight="bold")
        + scale_color_manual(values={"Win": HOT, "Loss": COLD, "Tie": MUTED},
                             breaks=["Win", "Loss"])
        + scale_size_manual(values={True: 3.2, False: 1.8}, guide=None)
        + scale_x_continuous(expand=(0.02, 0, 0.08, 0.8))
        + labs(**titles(finding, path, subtitle, title), x="game", caption=CAPTION)
        + spotlight_theme()
        + theme(axis_title_y=element_blank())
    )
    p.save(path, verbose=False)


def render_bump(data, finding, path):
    """Place in the year-to-date standings over the last 30 days."""
    rows = [{"date": pd.to_datetime(r["date"]), "rank": r["rank"]}
            for r in finding["rank_series"]]
    df = pd.DataFrame(rows)
    ac = accent(finding)
    c = finding["climb"]
    week_ago = df.iloc[-1]["date"] - pd.Timedelta(days=7)

    p = (
        ggplot(df, aes("date", "rank"))
        + geom_line(color=ac, size=1.4, lineend="round")
        + geom_point(df[df["date"] >= week_ago], color=ac, size=2.2, stroke=0)
        + geom_point(df.tail(1), color=ac, size=4)
        + annotate("text", x=df.iloc[-1]["date"] + pd.Timedelta(days=1),
                   y=df.iloc[-1]["rank"], label=f"#{c['to']}", ha="left",
                   va="center", color=INK, size=10, fontweight="bold")
        + scale_y_reverse(expand=(0.10, 0))
        + scale_x_date(date_breaks="1 week", date_labels="%b %-d",
                       expand=(0.02, 0, 0.02, 2.5))
        # a lower rank number is a better place, so to < from is a climb
        + labs(**titles(finding, path, f"{finding['label']} — place among all {c['field']} "
                                 f"city groups on the {data['month'][:4]} weighted "
                                 f"index, last {len(df)} days",
                        f"{finding['city']} "
                        f"{'climbing' if c['to'] < c['from'] else 'sliding'} "
                        f"through the year standings"),
               caption=CAPTION)
        + spotlight_theme()
        + theme(axis_title_x=element_blank(), axis_title_y=element_blank())
    )
    p.save(path, verbose=False)


def render_year(data, finding, path):
    """This year against the group's own past years, day of year for day of
    year, with the same point in each year marked."""
    current = int(data["month"][:4])
    cutoff = (datetime.strptime(data["reference_date"], "%Y%m%d")
              .date().timetuple().tm_yday)
    rows = [{"year": str(entry["year"]), "day": point["day"], "cum": point["cum"],
             "current": entry["year"] == current}
            for entry in finding["year_series"] for point in entry["series"]]
    df = pd.DataFrame(rows)
    past, now = df[~df["current"]], df[df["current"]]
    ends = past.sort_values("day").groupby("year", observed=True).tail(1)
    ends = spread_labels(ends, df["cum"].max() - df["cum"].min())
    # where each past year stood on this same date — the comparison the
    # headline is actually making. Pinned to the cutoff rather than to each
    # year's last game before it, so they line up on one date
    marks = (past[past["day"] <= cutoff].sort_values("day")
                 .groupby("year", observed=True).tail(1).assign(day=cutoff))
    end = now.iloc[-1]
    ends = clear_of(ends, end["day"], end["cum"], df["cum"].max() - df["cum"].min(),
                    before=15, after=45)
    ac = accent(finding)

    p = (
        ggplot()
        + geom_hline(yintercept=0, color=BASELINE, size=0.4)
        + geom_vline(xintercept=cutoff, color=BASELINE, size=0.4, linetype="dashed")
        + geom_line(past, aes("day", "cum", group="year"), color=FIELD, size=0.7,
                    alpha=field_alpha(past["year"].nunique()))
        + geom_point(marks, aes("day", "cum"), color=MUTED, size=2.2, stroke=0)
        + geom_text(ends, aes("day", "label_y", label="year"), ha="left",
                    va="center", nudge_x=4, color=MUTED, size=7.5)
        + geom_line(now, aes("day", "cum"), color=ac, size=1.5, lineend="round")
        + geom_point(now.tail(1), aes("day", "cum"), color=ac, size=3, stroke=0)
        + annotate("text", x=end["day"] + 4, y=end["cum"],
                   label=f"{current}: {end['cum']:+.1f}", ha="left", va="center",
                   color=INK, size=9, fontweight="bold")
        + scale_x_continuous(breaks=MONTH_STARTS, labels=MONTH_TICKS,
                             expand=(0.01, 0, 0.09, 0))
        + labs(**titles(finding, path, f"{finding['label']} — every game since January 1 "
                                 f"added up. The dots mark where each year stood on "
                                 f"this date."),
               caption=CAPTION)
        + spotlight_theme()
        + theme(axis_title=element_blank())
    )
    p.save(path, verbose=False)


def render_field(data, finding, path):
    """Where this year's index sits among all the city groups."""
    values = finding["field_values"]
    df = pd.DataFrame({"place": range(1, len(values) + 1), "weighted": values})
    place = finding["year"]["place"]
    mine = pd.DataFrame([{"place": place,
                          "weighted": finding["year"]["totals"]["weighted"]}])
    ac = accent(finding)

    p = (
        ggplot()
        + geom_hline(yintercept=0, color=BASELINE, size=0.4)
        + geom_point(df, aes("place", "weighted"), color=FIELD, size=2, stroke=0)
        + geom_point(mine, aes("place", "weighted"), color=ac, size=4.5, stroke=0)
        + annotate("text", x=place + len(values) * 0.02,
                   y=mine["weighted"].iloc[0],
                   label=f"#{place} of {finding['year']['field']}", ha="left",
                   va="center", color=INK, size=9, fontweight="bold")
        + scale_x_continuous(breaks=[1, 25, 50, 75, len(values)],
                             expand=(0.02, 0, 0.10, 0))
        + labs(**titles(finding, path, f"{finding['label']} — every city group's "
                                 f"{data['month'][:4]} weighted index, best to "
                                 f"worst. Metros with several teams appear once "
                                 f"per combination.",
                        f"Where {finding['city']} sits in the field"),
               x="place on the year", caption=CAPTION)
        + spotlight_theme()
        + theme(axis_title_y=element_blank())
    )
    p.save(path, verbose=False)


RENDERERS = {"race": render_race, "history": render_history,
             "teams": render_teams, "timeline": render_timeline,
             "bump": render_bump, "year": render_year, "field": render_field}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=None,
                        help="Content folder date (YYYY-MM-DD). Defaults to the newest folder.")
    parser.add_argument("--content-dir", default=CONTENT_DIR)
    args = parser.parse_args()

    if os.path.exists(os.path.join(args.content_dir, "findings.json")):
        folder = args.content_dir              # a run folder, written in place
    elif args.date:
        d = args.date
        if len(d) == 8 and d.isdigit():        # accept YYYYMMDD too
            d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        folder = os.path.join(args.content_dir, d)
    else:
        dated = sorted(d for d in os.listdir(args.content_dir)
                       if os.path.isdir(os.path.join(args.content_dir, d)))
        if not dated:
            raise SystemExit(f"No dated folders under {args.content_dir}/")
        folder = os.path.join(args.content_dir, dated[-1])

    with open(os.path.join(folder, "findings.json")) as f:
        data = json.load(f)

    for finding in data["findings"]:
        for image in finding["images"]:
            kind = image.rsplit("_", 1)[-1].removesuffix(".png")
            RENDERERS[kind](data, finding, os.path.join(folder, image))
        log.info("Rendered %s (%s)", finding["slug"], finding["headline"])

    # the folder is written in place, so last run's cards would otherwise
    # pile up next to this one's
    wanted = {image for f in data["findings"] for image in f["images"]}
    for name in sorted(os.listdir(folder)):
        if name.endswith(".png") and name not in wanted:
            os.remove(os.path.join(folder, name))
            log.info("Removed stale %s", name)
    if not data["findings"]:
        log.info("No findings in %s — nothing to render.", folder)
    log.info("Done: %s", folder)


if __name__ == "__main__":
    main()
