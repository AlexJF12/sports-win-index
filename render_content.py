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
                        a tile per game with the opponent and the score — or,
                        when one team ran it alone, a grid of cards
                        (turnaround) game by game, result-colored, with the
                        last-7-day flip picked out
    <slug>_bump.png     (climb) place in the year-to-date standings over the
                        last 30 days, featured group against the field

Charts are plotnine (grammar of graphics), 1600x900 at 2x, light surface —
all but the streak chart, a layout of tiles drawn in matplotlib directly.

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
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch
from matplotlib.textpath import TextPath
from plotnine import (aes, annotate, coord_flip, element_blank, expand_limits,
                      geom_col, geom_hline, geom_line, geom_point, geom_segment,
                      geom_step, geom_text, geom_vline, ggplot, labs,
                      position_dodge, scale_color_manual, scale_fill_manual,
                      scale_size_manual, scale_x_continuous, scale_x_date,
                      scale_y_reverse, theme)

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
NAME_PT, DATE_PT, HEAD_PT = 12, 7.5, 11

# The streak chart is drawn straight onto the canvas in inches rather than
# through plotnine: it is a layout of tiles, not data on axes, and a tile is
# only right when its text is measured against it. Title, subtitle and caption
# match spotlight_theme so it sits beside the other charts as one set.
FIG_W, FIG_H, MARGIN = 8.0, 4.5, 0.24
TILE_ROUND = 0.05       # corner radius, inches
GRID_MAX = 1.15         # the largest a card gets in the one-team grid
SANS = "sans-serif"     # what plotnine draws in, whatever matplotlibrc prefers


def text_inches(text, size, weight="normal"):
    """How wide a label prints, so the layout can make room for the longest
    team name rather than guess at it ("Timberwolves" is twice "Bears")."""
    path = TextPath((0, 0), text, size=size, prop=FontProperties(family=SANS, weight=weight))
    return path.get_extents().width / 72


def short_date(yyyymmdd):
    d = datetime.strptime(yyyymmdd, "%Y%m%d")
    return f"{d.strftime('%b')} {d.day}"


def matchup(game):
    """"vs CLE" at home, "@ CLE" away — the box-score convention."""
    return f"{'vs' if game.get('home') else '@'} {game['opponent']}"


TILE_PT = (13, 12, 11, 10, 9, 8.5, 8, 7.5, 6.5)
READABLE_PT = 8         # below this a tile gives up words before type size


def tile_text(games, tile_in, tile_h=None, max_pt=11):
    """What the tiles can say at this size: (top lines, score lines or None,
    type size). The matchup over the score where every tile fits them at a
    readable size, then the bare opponent over the score, then either without
    it, then nothing — each at the largest size that fits every tile, because
    "@ WPG" and "vs NY" are not the same width and a word cut by its tile
    reads as a bug. With `tile_h`, two lines have to fit the height as well."""
    room = tile_in - 0.08
    def fits(texts, size, weight="normal"):
        return all(text_inches(t, size, weight) <= room for t in texts if t)
    def tall_enough(size, two):
        if tile_h is None:
            return True
        return (size + (size - 1 if two else 0)) * 1.3 / 72 + 0.08 <= tile_h
    full = [matchup(g) for g in games]
    bare = [g["opponent"] for g in games]
    scores = [g.get("score") or "" for g in games]
    has_scores = any(scores)
    sizes = [pt for pt in TILE_PT if pt <= max_pt]
    for top, with_score, floor in ((full, True, READABLE_PT), (bare, True, READABLE_PT),
                                   (full, False, READABLE_PT), (bare, False, 0)):
        if with_score and not has_scores:
            continue
        for size in sizes:
            if size < floor:
                break
            if (fits(top, size, "bold") and tall_enough(size, with_score)
                    and (not with_score or fits(scores, size - 1))):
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


def grid_shape(cells, width, height, gap):
    """(columns, rows, card size) for the one-team grid: the largest square
    cards the space allows, but one row — the run as a chain — whenever that
    costs less than a tenth of the size."""
    shapes = []
    for cols in range(1, cells + 1):
        rows = -(-cells // cols)
        size = min((width + gap) / cols - gap, (height + gap) / rows - gap, GRID_MAX)
        shapes.append((cols, rows, size))
    best = max(size for _, _, size in shapes)
    return min((s for s in shapes if s[2] >= 0.9 * best), key=lambda s: (s[1], -s[2]))


class Canvas:
    """An 8x4.5in figure whose axes are its own inches, y up from the bottom."""

    def __init__(self):
        self.fig = Figure(figsize=(FIG_W, FIG_H), dpi=200, facecolor=SURFACE)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, FIG_W)
        self.ax.set_ylim(0, FIG_H)
        self.ax.axis("off")

    def text(self, x, y, s, size, color, weight="normal", **kw):
        kw.setdefault("ha", "center")
        kw.setdefault("va", "center")
        self.ax.text(x, y, s, fontsize=size, color=color, fontweight=weight,
                     family=SANS, **kw)

    def box(self, x, y, w, h, fill, edge=None, lw=0, dashed=False, r=TILE_ROUND,
            alpha=1.0):
        self.ax.add_patch(FancyBboxPatch(
            (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={min(r, w / 2, h / 2)}",
            facecolor=fill, edgecolor=edge or "none", linewidth=lw, alpha=alpha,
            linestyle=(0, (3, 2)) if dashed else "solid"))

    def frame(self, title, subtitle, caption):
        """Title, subtitle and caption as spotlight_theme sets them; returns
        the (top, bottom) of the space left between them for the chart."""
        y = FIG_H - MARGIN
        self.text(MARGIN, y, title, 14, INK, "bold", ha="left", va="top", linespacing=1.15)
        y -= (title.count("\n") + 1) * 14 * 1.15 * 1.17 / 72 + 0.1
        self.text(MARGIN, y, subtitle, 10, INK_2, ha="left", va="top", linespacing=1.25)
        y -= (subtitle.count("\n") + 1) * 10 * 1.25 * 1.17 / 72
        self.text(FIG_W - MARGIN, MARGIN, caption, 6.5, MUTED, ha="right", va="bottom")
        return y - 0.3, MARGIN + 6.5 * 1.2 / 72 + 0.2

    def save(self, path):
        self.fig.savefig(path, dpi=200, facecolor=SURFACE)


def plural(word, n):
    return f"{n} {word}" if n == 1 else f"{n} {word}{'es' if word == 'loss' else 's'}"


def render_streak(data, finding, path):
    """Who won each game of the run, in the order they were played.

    A group's streak is every team's games interleaved — "Chicago has won 9
    straight" is the Bulls, the Blackhawks and the Bears taking turns — and
    the step chart this replaced drew all nine as the same blue dot on a
    weighted-index axis nobody outside the site can read. Now each game is a
    tile carrying the opponent and the score, the first thing a fan looks for.
    Blue is still a win and red a loss, as on every other chart, so teams are
    told apart by position: a lane each, named at the left (render_lanes).
    A run that is all one team's has nothing to tell apart, and is the most
    common kind, so it gets the room instead: the tiles wrap into a grid of
    cards with the game number and date on each (render_cards).

    Either way the game that ended the run before this one opens it, so the
    run has a start, and a dashed tile closes it, because the next game is
    the question the post asks.
    """
    s = finding["streak"]
    run = [g for g in finding["timeline"] if g["phase"] == "streak"]
    lead_in = [g for g in finding["timeline"] if g["phase"] != "streak"][-1:]
    teams = s.get("teams") or run_teams(run)
    word = STREAK_TEXT[s["type"]]
    order = [t["nickname"] for t in teams]
    order += [g["nickname"] for g in lead_in if g["nickname"] not in order]
    if len(order) == 1:
        subtitle = (f"All {plural(word, len(run))} by the {order[0]} — every {word} in "
                    f"order, with the score")
    else:
        subtitle = f"{finding['label']} — every {word} in order, with the score"
    other = (f"Who won each game of {finding['city']}'s run" if s["type"] == "W"
             else f"Who lost each game of {finding['city']}'s run")
    canvas = Canvas()
    top, bottom = canvas.frame(**titles(finding, path, subtitle, other),
                               caption=RUN_CAPTION[s["type"]])
    draw = render_cards if len(order) == 1 else render_lanes
    draw(canvas, top, bottom, run, lead_in, teams, order, accent(finding), word)
    canvas.save(path)


def lead_in_style(game):
    """The game before the run: an outline in its own result's color."""
    return {"W": HOT, "L": COLD}.get(game["result"], MUTED), f"last {STREAK_TEXT[game['result']]}"


def render_lanes(c, top, bottom, run, lead_in, teams, order, ac, word):
    """A lane per team, a column per game, the game numbers above and the
    dates below. Lanes grow to fill the height when there are few of them,
    up to a little taller than a tile is wide."""
    n, rows = len(run), len(order)
    left, right = MARGIN, FIG_W - MARGIN
    label_w = max(text_inches(nick, NAME_PT, "bold") for nick in order) + 0.28
    split = 0.1 if lead_in else 0.0            # the gap before the run starts
    cols = len(lead_in) + n + 1
    cw = (right - (left + label_w) - split) / cols
    gap = min(0.06, cw * 0.12)
    tile_w = cw - gap
    head_h, date_h = 0.34, 0.3
    games = lead_in + run
    # Lanes are a little taller than a tile is wide, so tiles stay tiles; a
    # long run whose tiles are too narrow for words reads as a barcode
    # instead, and its bars may stand taller to fill the space.
    worded = tile_text(games, tile_w)[0] is not None
    tallest = max(0.5, min(1.0, tile_w * 1.25 + 0.08)) if worded else 0.75
    lane_h = min((top - bottom - head_h - date_h) / rows, tallest)
    tile_h = lane_h - 0.1
    block = head_h + rows * lane_h + date_h
    lanes_top = top - (top - bottom - block) / 2 - head_h
    lanes_bottom = lanes_top - rows * lane_h

    def cx(col):                               # col 0 is the lead-in if any
        return left + label_w + (col + 0.5) * cw + (split if lead_in and col >= 1 else 0)

    first_run = len(lead_in)
    lane_y = {nick: lanes_top - (i + 0.5) * lane_h for i, nick in enumerate(order)}
    for nick, y in lane_y.items():
        c.box(cx(first_run) - cw / 2, y - lane_h / 2 + 0.03, cw * n, lane_h - 0.06,
              GRID, alpha=0.35, r=0.06)
    counts = {t["nickname"]: t["games"] for t in teams}
    two_lines = lane_h >= 0.55           # else the tally crowds the next name
    for nick, y in lane_y.items():
        tally = plural(word, counts[nick]) if nick in counts else "none in the run"
        if two_lines:
            c.text(left, y + 0.1, nick, NAME_PT, INK, "bold", ha="left")
            c.text(left, y - 0.13, tally, 9, MUTED, ha="left")
        else:
            c.text(left, y, nick, NAME_PT, INK, "bold", ha="left")

    top_lines, scores, pt = tile_text(games, tile_w, tile_h)
    for col, game in enumerate(games):
        x, y = cx(col), lane_y[game["nickname"]]
        if game["phase"] == "streak":
            c.box(x - tile_w / 2, y - tile_h / 2, tile_w, tile_h, ac)
            ink = SURFACE
        else:
            ring, _ = lead_in_style(game)
            c.box(x - tile_w / 2, y - tile_h / 2, tile_w, tile_h, SURFACE, ring, lw=1.6)
            ink = INK_2
        if top_lines:
            if scores:
                c.text(x, y + pt * 0.65 / 72, top_lines[col], pt, ink, "bold")
                c.text(x, y - (pt - 1) * 0.75 / 72, scores[col], pt - 1, ink)
            else:
                c.text(x, y, top_lines[col], pt, ink, "bold")

    # the next game: one dashed column across every lane
    nx = cx(cols - 1)
    c.box(nx - tile_w / 2, lanes_bottom + 0.05, tile_w, lanes_top - lanes_bottom - 0.1,
          "none", ac, lw=1.3, dashed=True)
    if lead_in:
        c.ax.plot([cx(0) + cw / 2 + split / 2] * 2, [lanes_bottom + 0.03, lanes_top - 0.03],
                  color=BASELINE, lw=1)

    # game numbers over the columns, as many as fit; "next?" and "last loss"
    # always. Dates once per day, under the middle of that day's games
    head_pt = HEAD_PT if cw >= 0.4 else HEAD_PT - 2
    head_y, date_y = lanes_top + head_h / 2, lanes_bottom - date_h / 2
    fixed = [(n + first_run, f"{n + 1}?", text_inches(f"{n + 1}?", head_pt, "bold"))]
    lead_label = None
    if lead_in:
        _, lead_label = lead_in_style(lead_in[0])
        if text_inches(lead_label, DATE_PT) > cw - 0.04:
            lead_label = lead_label.replace(" ", "\n")
        fixed.append((0, lead_label, max(text_inches(p, DATE_PT)
                                          for p in lead_label.split("\n"))))
        c.text(cx(0), head_y, lead_label, DATE_PT, MUTED, linespacing=1.1)
    c.text(nx, head_y, f"{n + 1}?", head_pt, INK, "bold")
    shift = [(x - first_run + 1, label, w) for x, label, w in fixed]   # in game numbers
    for k in game_counts(n, shift, head_pt, cw):
        c.text(cx(k - 1 + first_run), head_y, str(k), head_pt, INK, "bold")
    days = {}
    for col, game in enumerate(games):
        days.setdefault(game["date"], []).append(cx(col))
    items = [(nx / cw, "next", text_inches("next", DATE_PT))]
    items += [(sum(xs) / len(xs) / cw, short_date(d), text_inches(short_date(d), DATE_PT))
              for d, xs in sorted(days.items())]
    for x, label, _ in keep_apart(items, cw, gap=0.15):
        c.text(x * cw, date_y, label, DATE_PT, MUTED)


def render_cards(c, top, bottom, run, lead_in, teams, order, ac, word):
    """One team's run: the tiles wrap into a grid of square cards, each with
    its game number and date in the top corners, the matchup and the score.
    A run of four reads as one chain; a run of twenty-one as three rows."""
    games = lead_in + run
    cells = len(games) + 1
    gap = 0.08
    cols, rows, size = grid_shape(cells, FIG_W - 2 * MARGIN, top - bottom, gap)
    width, height = cols * size + (cols - 1) * gap, rows * size + (rows - 1) * gap
    x0 = (FIG_W - width) / 2
    y0 = top - (top - bottom - height) / 2

    def corner(k):
        r, col = divmod(k, cols)
        return x0 + col * (size + gap), y0 - r * (size + gap) - size

    top_lines, scores, pt = tile_text(games, size, size * 0.62, max_pt=14)
    small = max(6.5, min(9, size * 8.5))
    inset = 0.07 + size * 0.03
    for k, game in enumerate(games):
        x, y = corner(k)
        mid = x + size / 2
        if game["phase"] == "streak":
            c.box(x, y, size, size, ac, r=0.07)
            ink, faint, label = SURFACE, SURFACE, str(k + 1 - len(lead_in))
        else:
            ring, label = lead_in_style(game)
            c.box(x, y, size, size, SURFACE, ring, lw=1.8, r=0.07)
            ink, faint = INK_2, MUTED
        date = short_date(game["date"])
        if text_inches(label, small, "bold") + text_inches(date, small) + 2 * inset + 0.06 > size:
            date = ""                          # the number matters more
        c.text(x + inset, y + size - inset, label, small, faint, "bold", ha="left", va="top",
               alpha=0.9)
        if date:
            c.text(x + size - inset, y + size - inset, date, small, faint, ha="right", va="top",
                   alpha=0.9)
        body = y + size * 0.42
        if top_lines and scores:
            c.text(mid, body + pt * 0.62 / 72, top_lines[k], pt, ink, "bold")
            c.text(mid, body - (pt - 1) * 0.8 / 72, scores[k], pt - 1, ink)
        elif top_lines:
            c.text(mid, body, top_lines[k], pt, ink, "bold")

    x, y = corner(len(games))
    c.box(x, y, size, size, "none", ac, lw=1.5, dashed=True, r=0.07)
    c.text(x + inset, y + size - inset, "next", small, MUTED, ha="left", va="top")
    c.text(x + size / 2, y + size * 0.42, f"{len(run) + 1}?",
           min(22, max(11, size * 20)), INK, "bold")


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
