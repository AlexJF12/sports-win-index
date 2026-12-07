#!/usr/bin/env python3
"""
What each post says on Bluesky.

Two rules, both learned from reading the account's own timeline back.

Plain language. The site's index is "weighted", and a stranger scrolling past
has never heard of it, so nothing here says "+34.8 weighted". A hook is made
of things every fan already reads: a record, a streak, a place in a ranking,
a score.

No line is the same every time. Each type has several ways to open and several
questions to close on, and `n` — how many posts of the type have gone out
before this one — walks through them in turn. The opening and the question
step at different rates, so the pairs don't repeat in lockstep either, and
replaying a date gives the same words because `n` is counted from the posts
before it.

Every function returns the text above the link, short enough that
share_bluesky.compose() never has to trim it (tests/test_hooks.py holds each
variant to that).
"""

from datetime import date

from fandom_analysis import MONTH_NAMES, ordinal, standing


def turn(options: list, n: int, stride: int = 1) -> str:
    """The n-th option, going round. A stride that shares no factor with the
    number of options still visits every one."""
    return options[(n * stride) % len(options)]


def rec(row: dict) -> str:
    return f"{row['w']}-{row['l']}" + (f"-{row['t']}" if row.get("t") else "")


def lines(*parts: str) -> str:
    return "\n".join(part for part in parts if part)


def nicknames(label: str) -> str:
    """"Boston: Red Sox/Celtics" -> "Red Sox, Celtics"."""
    return label.split(": ", 1)[-1].replace("/", ", ")


# --- city of the day ----------------------------------------------------------

DAILY_OPEN = [
    "City of the day: {city} ({teams})",
    "Today's city: {city}. {teams}.",
    "{city}, you're up. ({teams})",
    "Checking in on {city}: {teams}",
    "Spotlight on {city} ({teams})",
]
MONTH_NEAR_EDGE = 3     # top three or bottom three of its own record

DAILY_ASK = [
    "{city} fans: does that sound right?",
    "Better or worse than you expected?",
    "What's the mood in {city}?",
    "Where does this year end up?",
    "Did anyone see this coming?",
]


def daily_hook(facts: dict, n: int = 0) -> str:
    city, season, month, recent = (facts["city"], facts["season"], facts["month"],
                                   facts["recent"])
    detail = f"{rec(season)} in {facts['year']}."
    if month:
        so_far = " so far" if month["in_progress"] else ""
        detail += f" {month['name']}{so_far}: {rec(month)}"
        # where the month ranks is only worth the words near either end
        if min(month["place"] - 1, month["worse"]) < MONTH_NEAR_EDGE:
            detail += (f", {standing(month['place'] - 1, month['worse'], month['field'])}"
                       f" on record")
        detail += "."
    elif recent["games"]:
        detail += f" Last 30 days: {rec(recent)}."
    return lines(turn(DAILY_OPEN, n).format(city=city, teams=nicknames(facts["label"])),
                 detail, turn(DAILY_ASK, n, 2).format(city=city))


def daily_score(facts: dict) -> float:
    """How much of a story an ordinary city's morning is: a month at the very
    top or bottom of its own record, a long run, or just a check-in."""
    month, run = facts["month"], facts["recent"]["longest"]
    if month and month["field"] >= 5 and (month["place"] == 1 or month["worse"] == 0):
        return 0.75
    if run and run["length"] >= 6:
        return 0.6
    return 0.5


# --- record watch -------------------------------------------------------------

RECORD_ASK = {
    "hot": ["How long does it last?", "Real, or just a hot stretch?",
            "Who saw this coming?", "Is anyone stopping them?", "Too good to last?"],
    "cold": ["How much worse can it get?", "Where's the bottom?",
             "When does it turn around?", "Rock bottom, or not yet?",
             "What has to change?"],
}


# A streak post's chart ends on a dashed column headed "10?", so its question
# is about that game: a prediction anyone can make, and a reply that names a
# team. {next} is the game that would extend the run.
STREAK_ASK = {
    "W": ["Who makes it {next}?", "Which team keeps it going?", "Does it get to {next}?",
          "Who snaps it?", "How far does this go?"],
    "L": ["Who finally ends it?", "Does it get to {next}?", "Which team snaps it?",
          "Where's the bottom?", "Who stops the bleeding?"],
}
# what compose() leaves the hook beside the shortened link and the longest
# hashtag foot discovery.py writes (tests/test_hooks.py: 290 - 34 - 26)
HOOK_ROOM = 230
MORE = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five"}


def run_split(run: dict) -> str:
    """"The wins: Bulls 4, Blackhawks 4, Bears 1." — whose run it is, the
    same split the chart's lanes show. One team's run says so instead."""
    teams = run.get("teams") or []
    if not teams:
        return ""
    if len(teams) == 1:
        return f"All {run['length']} by the {teams[0]['nickname']}."
    word = "wins" if run["type"] == "W" else "losses"
    return (f"The {word}: "
            + ", ".join(f"{t['nickname']} {t['games']}" for t in teams) + ".")


def run_stakes(run: dict) -> str:
    """What the next few games are playing for: the group's longest run since
    records began. A record that is out of reach is only worth a number."""
    if run["record"]:
        return "No run this long since records began in 2010."
    more = run["prior_best"] - run["length"] + 1
    if more in MORE:
        word = "win" if run["type"] == "W" else "loss"
        noun = word if more == 1 else ("losses" if word == "loss" else "wins")
        return (f"{MORE[more]} more {noun} and it's the longest since records "
                f"began in 2010.")
    return f"Their longest since 2010: {run['prior_best']}."


def driver(finding: dict) -> dict | None:
    """The team doing most of it this week."""
    playing = [t for t in finding["per_team"] if t["week"]["games"]]
    return max(playing, key=lambda t: abs(t["week"]["weighted"])) if playing else None


def record_hook(finding: dict, n: int = 0) -> str:
    kind, month = finding["kind"], finding["month_totals"]
    lead = driver(finding)
    led = (f" The {lead['nickname']} are {rec(lead['week'])} this week."
           if lead and len(finding["per_team"]) > 1 else "")
    if kind == "streak":
        # who won them (the chart's lanes), what the next games are playing
        # for, and the question the chart's empty column asks. When that is
        # too long the stakes are dropped before the teams: the team names are
        # what a fan stops for, and what discovery.py finds hashtags in
        run = finding["streak"]
        ask = turn(STREAK_ASK[run["type"]], n).format(next=run["length"] + 1)
        for parts in ((finding["headline"], run_split(run), run_stakes(run), ask),
                      (finding["headline"], run_split(run), ask),
                      (finding["headline"], run_stakes(run), ask)):
            text = lines(*parts)
            if len(text) <= HOOK_ROOM:
                return text
        return lines(finding["headline"], ask)
    elif kind == "year":
        totals = finding["year"]["totals"]
        detail = f"{rec(totals)} on the year."
        if month["games"]:
            detail += f" This month: {rec(month)}."
    elif kind == "month":
        detail = f"{rec(month)} this month.{led}"
    elif kind == "turnaround":
        detail = f"{rec(month)} on the month now.{led}"
    else:
        climb = finding["climb"]
        detail = (f"{ordinal(climb['from'])} to {ordinal(climb['to'])} of "
                  f"{climb['field']} in seven days.{led}")
    return lines(finding["headline"], detail,
                 turn(RECORD_ASK[finding["direction"]], n))


def record_score(finding: dict) -> float:
    """News value, which is not the detector's own score: that one measures
    how far from the group's norm a number sits, and a 3-0 week after an 0-4
    start is a long way from the norm and not much of a story."""
    kind = finding["kind"]
    if kind == "streak":
        run = finding["streak"]
        return 1.0 if run["record"] else min(0.9, 0.4 + 0.04 * run["length"])
    if kind == "month":
        if finding.get("rank") != 1:
            return 0.5
        return 0.95 if finding.get("basis") == "all" else 0.8
    if kind == "year":
        # true every day for months once it is true at all, so it sits under
        # the things that happened this week
        return 0.7 if finding["year"]["rank"] == 1 else 0.55
    if kind == "turnaround":
        return 0.3 + min(0.3, finding["month_totals"]["games"] / 40)
    return 0.3


# --- hot & cold ---------------------------------------------------------------

HOTCOLD_ASK = [
    "Which run ends first?",
    "Who blinks first?",
    "Which streak is still going a week from now?",
    "Which fans are enjoying this more? (Easy one.)",
    "Either of these reaching {target}?",
]


def run_line(icon: str, row: dict, split: str) -> str:
    word = "wins" if row["type"] == "W" else "losses"
    return f"{icon} {row['city']}: {row['length']} straight {word} ({split})"


def hotcold_hook(hot: dict, cold: dict, hot_split: str, cold_split: str,
                 n: int = 0) -> str:
    target = max(hot["length"], cold["length"]) + 3
    return lines(run_line("🔥", hot, hot_split), run_line("🧊", cold, cold_split),
                 turn(HOTCOLD_ASK, n).format(target=target))


def hotcold_score(hot: dict, cold: dict, last_cities: list = ()) -> float:
    """The longer the run the bigger the story — and a smaller one each time
    it is the same two cities as the last hot & cold post."""
    longest = max(hot["length"], cold["length"])
    score = max(0.2, min(1.0, 0.2 + 0.07 * (longest - 4)))
    repeats = len({hot["city"], cold["city"]} & set(last_cities))
    return round(score * (1, 0.8, 0.6)[repeats], 3)


# --- head to head -------------------------------------------------------------
#
# A head-to-head used to ask "who's had the better year?" of two cities whose
# places in the standings already answered it. Now it leads with an angle from
# h2h_angles.py, the thing about the pair the standings hide, and asks a
# question the numbers can't settle. Each angle has its own words below; the
# facts behind them are in angle["facts"].

H2H_ROOM = 228      # what compose() leaves a hook beside the longest link and
                    # hashtags (tests/test_hooks.py holds every variant to it)
SPORT = {"mlb": "baseball", "nba": "basketball", "nhl": "hockey", "nfl": "football"}
TIMES = {1: "once", 2: "twice"}
WAY_BEHIND = 8      # places apart before "way behind" is the right words

COMEBACK_OPEN = [
    "{low}: {b} {pb_then} of {field} cities, {a} {pa_then}. Now {a} is ahead.",
    "On {low}, {a} was {pa_then} of {field} and {b} {pb_then}. {a} has passed them.",
    "{a} was {pa_then} on {low}, {way}behind {b} ({pb_then}). Not anymore.",
]
COMEBACK_ASK = ["Can {a} hold on?", "Who saw that coming?", "{b} fans: what happened?",
                "Does {b} have an answer?"]

CLOSING_OPEN = [
    "{b} has wiped out {pct} of {as} lead since {peak}.",
    "{a} was well clear of {b} on {peak}. {b} has taken back {pct} of it.",
    "{b} is reeling in {a}: {pct} of the gap gone since {peak}.",
]
CLOSING_ASK = ["Does {b} get there?", "Can {a} hang on?", "{a} fans: nervous?",
               "Who blinks first?"]

LEVEL_OPEN = [
    "{a} {pa} of {field}, {b} {pb}, and one {win} would swap them.",
    "One {win}. That's all that separates {a} and {b}.",
    "{a} and {b} could hardly be closer: one {win} would flip them.",
]
LEVEL_ASK = ["Who's ahead a week from now?", "Which way does it go?", "Who gets the next one?"]

SPLIT_OPEN = [
    "{a} is {pa} of {field}, {b} {pb}. Team for team, it's {ka}-{kb}.",
    "The standings say {a} ({pa}) over {b} ({pb}). Team for team, it's {ka}-{kb}.",
    "{a} {pa}, {b} {pb}. But team for team, {b} wins {kb} of {n}.",
]
SPLIT_MORE = [
    "{a} is {pa} of {field}, {b} {pb}. Team for team, {b} wins {kb} of {n}.",
    "The standings say {a} ({pa}) over {b} ({pb}). Team for team, {b} wins {kb} of {n}.",
    "{a} {pa}, {b} {pb}. But team for team, {b} wins {kb} of {n}.",
]
SPLIT_ASK = ["{b} fans: would you swap the {winners} for the {decider}?",
             "One great team or a deeper city: which would you rather have?",
             "Which matchup would you flip?"]

FLIP_OPEN = [
    "Take {sport} out and {b} is ahead of {a}.",
    "{a} {pa} of {field}, {b} {pb}. Without {sport}, it's {b} ahead.",
    "All of {as} lead over {b}, and then some, is {sport}.",
]
ONE_OPEN = [
    "{a} {pa} of {field}, {b} {pb}, and most of the gap is {sport}.",
    "Most of {as} lead over {b} is one matchup.",
    "{a} vs {b} mostly comes down to {sport}.",
]
DECIDER_ASK = ["Is it all on the {loser}?", "How much should one team decide?",
               "{b} fans: fair, or not?"]

HISTORY_NEVER = [
    "{a} is ahead of {b} on {day}. In the last {n} years, that never happened.",
    "First time in at least {n} years: {a} ahead of {b} on {day}.",
    "{a} ahead of {b} on {day}? Not once in the last {n} years. Until now.",
]
HISTORY_RARE = [
    "{a} ahead of {b} on {day}? In the last {n} years: {times}, last in {last}.",
    "{a} is ahead of {b}. On {day}, that's happened {times} in {n} years (last: {last}).",
    "Rare sight: {a} ahead of {b} on {day}. {Times} in the last {n} years.",
]
HISTORY_ASK = ["New normal, or a one-off?", "Is this the year it sticks?",
               "{b} fans: worried yet?"]

MEETINGS_OPEN = [
    "{a} is {pa} of {field}, {b} {pb}. But head to head, {bs} teams are {wb}-{wa}.",
    "{bs} teams are {wb}-{wa} against {as} this year. {a} is still ahead, {pa} to {pb}.",
    "The standings say {a} ({pa}) over {b} ({pb}). The games between them say {b}, {wb}-{wa}.",
]
MEETINGS_ASK = ["Standings or head to head: which counts more?", "So who's really better?",
                "Does beating them count for more?"]


def of(city: str) -> str:
    """"Boston's", "Las Vegas'"."""
    return f"{city}'" if city.endswith("s") else f"{city}'s"


def short_day(day) -> str:
    return day.strftime("%b %-d")


def joined(names: list) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def h2h_words(angle: dict) -> dict:
    """The names and numbers every angle's words are made from."""
    f = angle["facts"]
    words = {"a": f["city_a"], "b": f["city_b"], "as": of(f["city_a"]), "bs": of(f["city_b"]),
             "pa": ordinal(f["a"]["place"]),
             "pb": ordinal(f["b"]["place"]), "field": f["field"], "day": short_day(f["ref"])}
    kind = angle["angle"]
    if kind == "comeback":
        words["low"] = short_day(angle["low_day"])
        then = angle.get("then")
        if then:
            words["pa_then"], words["pb_then"] = ordinal(then[0]), ordinal(then[1])
        words["way"] = "way " if not then or then[0] - then[1] >= WAY_BEHIND else ""
    elif kind == "closing":
        # rounded down, so a lead that is 99.6% gone is never "100% gone"
        # while it is still there
        share = angle["share"]
        words.update(peak=short_day(angle["peak_day"]),
                     pct="nearly all" if share >= 0.95 else f"{int(share * 100)}%")
    elif kind == "level":
        words["win"] = f"{f['city_b']} win" if angle["any"] else f"{angle['team']} win"
    elif kind == "leagues":
        top = angle["top"]
        lead, trail = f["leagues_a"][top], f["leagues_b"][top]
        words.update(sport=SPORT[top], decider=lead["nickname"], loser=trail["nickname"],
                     ka=len(angle["a_wins"]), kb=len(angle["b_wins"]), n=len(angle["shared"]),
                     winners=joined([f["leagues_b"][lg]["nickname"] for lg in angle["b_wins"]]),
                     edge=f"{lead['nickname']} ({rec(lead)}) over the "
                          f"{trail['nickname']} ({rec(trail)})")
    elif kind == "history":
        k = len(angle["ahead"])
        times = TIMES.get(k, f"{k} times")
        words.update(n=len(angle["past"]), last=angle["last"], times=times,
                     Times=times[0].upper() + times[1:])
    elif kind == "meetings":
        words.update(wa=angle["won_a"], wb=angle["won_b"])
    return words


def h2h_title(angle: dict) -> str:
    """The post's headline, which is also its lead chart's title: the angle,
    said once, plainly."""
    w, kind = h2h_words(angle), angle["angle"]
    if kind == "comeback":
        month = MONTH_NAMES[angle["low_day"].month]
        return f"{w['a']} was {w['way']}behind {w['b']} in {month}. Not anymore."
    if kind == "closing":
        return f"{w['b']} has wiped out {w['pct']} of {w['as']} lead since {w['peak']}"
    if kind == "level":
        return f"One {w['win']} would put {w['b']} ahead of {w['a']}"
    if kind == "leagues":
        variant = angle["variant"]
        if variant == "split":
            if w["kb"] > w["ka"]:
                return f"Team for team, {w['b']} beats {w['a']} {w['kb']}-{w['ka']}"
            return f"Team for team, {w['a']} and {w['b']} split {w['ka']}-{w['kb']}"
        if variant == "flip":
            return f"Take {w['sport']} out and {w['b']} is ahead of {w['a']}"
        return f"{w['a']} vs {w['b']} comes down to {w['sport']}"
    if kind == "history":
        if not angle["ahead"]:
            return f"{w['a']} is ahead of {w['b']} on {w['day']}. In the last {w['n']} years, never."
        return f"{w['a']} ahead of {w['b']} on {w['day']}? {w['Times']} in the last {w['n']} years"
    return f"{w['bs']} teams are {w['wb']}-{w['wa']} against {w['as']} this year"


def h2h_asks(angle: dict) -> list:
    kind = angle["angle"]
    if kind == "leagues":
        return SPLIT_ASK if angle["variant"] == "split" else DECIDER_ASK
    return {"comeback": COMEBACK_ASK, "closing": CLOSING_ASK, "level": LEVEL_ASK,
            "history": HISTORY_ASK, "meetings": MEETINGS_ASK}[kind]


def h2h_lines(angle: dict, n: int) -> tuple:
    """(claim, evidence, question). The evidence is a list of ways to say
    the numbers under the claim, fullest first, so a hook that runs long can
    give up detail before it gives up the point."""
    w, kind, f = h2h_words(angle), angle["angle"], angle["facts"]
    if kind == "comeback":
        claim = (turn(COMEBACK_OPEN, n).format(**w) if "pa_then" in w
                 else f"{w['a']} was {w['way']}behind {w['b']} on {w['low']}. Not anymore.")
        evidence = [f"Since then: {w['as']} teams {rec(angle['since_a'])}, "
                    f"{w['bs']} {rec(angle['since_b'])}."]
    elif kind == "closing":
        claim = turn(CLOSING_OPEN, n).format(**w)
        records = (f"Since then: {w['bs']} teams {rec(angle['since_b'])}, "
                   f"{w['as']} {rec(angle['since_a'])}.")
        pass_day, pace = angle["pass_day"], ""
        if pass_day and pass_day.year == f["ref"].year:
            pace = f"At this pace {w['b']} passes them around {short_day(pass_day)}."
        elif pass_day:
            late = (pass_day - date(f["ref"].year, 12, 31)).days
            pace = (f"At this pace {w['b']} gets there {short_day(pass_day)}, "
                    f"{late} day{'s' if late > 1 else ''} after the year ends.")
        # the pass date is the stakes; the records only back it up
        evidence = [f"{records} {pace}".strip(), pace] if pace else [records]
    elif kind == "level":
        claim, evidence = turn(LEVEL_OPEN, n).format(**w), []
    elif kind == "leagues":
        variant = angle["variant"]
        if variant == "split":
            claim = turn(SPLIT_MORE if w["kb"] > w["ka"] else SPLIT_OPEN, n).format(**w)
        else:
            claim = turn(FLIP_OPEN if variant == "flip" else ONE_OPEN, n).format(**w)
        edge = f"{w['as']} edge: the {w['edge']}"
        alone = angle.get("unmatched")
        evidence = [f"{edge}."]
        if alone in f["leagues_b"]:
            row = f["leagues_b"][alone]
            evidence.insert(0, f"{edge}, and no {SPORT[alone]} team to match the "
                               f"{row['nickname']} ({rec(row)}).")
        elif alone:
            row = f["leagues_a"][alone]
            evidence.insert(0, f"{edge}, plus the {row['nickname']} ({rec(row)}): "
                               f"{w['b']} has no {SPORT[alone]} team.")
    elif kind == "history":
        claim = turn(HISTORY_RARE if angle["ahead"] else HISTORY_NEVER, n).format(**w)
        evidence = [f"This year: {w['a']} {w['pa']} of {w['field']}, {w['b']} {w['pb']}."]
    else:
        claim, evidence = turn(MEETINGS_OPEN, n).format(**w), []
    # the question steps at its own rate, so a claim and a question don't
    # come round together
    asks = h2h_asks(angle)
    return claim, evidence, turn(asks, n, 2 if len(asks) % 2 else 3).format(**w)


def h2h_hook(angle: dict, game: str | None, n: int = 0) -> str:
    """The angle, the numbers under it, last night's game if they just played
    and there's room, and a question the numbers can't answer.

    When it runs long, last night's game goes first, then the question gives
    way to the shortest one the angle has, then the numbers are said more
    briefly; the claim and a question always stay.
    """
    claim, evidence, ask = h2h_lines(angle, n)
    peg = f"{short_day(angle['facts']['ref'])}: {game}." if game else ""
    short = min(h2h_asks(angle), key=len).format(**h2h_words(angle))
    tries = []
    for depth, said in enumerate(evidence + [""]):
        tries += ([(claim, said, peg, ask)] if depth == 0 else []) + \
                 [(claim, said, ask), (claim, said, short)]
    for parts in tries:
        text = lines(*parts)
        if len(text) <= H2H_ROOM:
            return text
    return text


NO_GAME = 0.85              # a pair whose teams didn't just play: no reason today
ANGLE_REPEAT = (0.7, 0.85)  # the last head-to-head's angle, and the one before
CITY_REPEAT = 0.7           # each of the pair's cities in a recent head-to-head


def h2h_score(angle: dict, game: bool, last_angles: list = (),
              recent_cities: set = frozenset()) -> float:
    """How much of a story the angle is: its own score (how far it overturns
    the standings), less with no game last night, less again when the last
    head-to-head or the one before told the same kind of story, less for each
    city that was in one lately, and a little more for two cities near the
    top.

    The city rule is there because one surge is many angles: a city that
    climbs from 33rd to 16th has passed half a dozen others, and every one of
    them is a comeback. That is one story, and it gets told once.
    """
    f = angle["facts"]
    top = 1 - ((f["a"]["place"] + f["b"]["place"]) / 2 - 1) / max(f["field"] - 1, 1)
    score = angle["score"] * (1.0 if game else NO_GAME)
    for back, kind in enumerate(list(last_angles)[:len(ANGLE_REPEAT)]):
        if kind == angle["angle"]:
            score *= ANGLE_REPEAT[back]
            break
    score *= CITY_REPEAT ** len({f["city_a"], f["city_b"]} & set(recent_cities))
    return round(score + 0.1 * top, 3)


# --- time machine -------------------------------------------------------------

TIME_OPEN = [
    "{ago} this month: {city} took the {month} {year} banner, {record}{star}.",
    "Throwback: {month} {year} belonged to {city}. {record}{star}.",
    "Rewind to {month} {year}. {city} went {record}{star} and took the banner.",
    "{month} {year}: nobody was better than {city}. {record}{star}.",
    "Remember {month} {year}? {city} went {record}{star}.",
]
TIME_ASK = [
    "Remember that month?",
    "Feels like a long time ago, doesn't it?",
    "Who was on those teams?",
    "Better then, or better now?",
    "Where were you for that one?",
]


def timemachine_hook(city: str, month: str, year: int, ago: str, champ: dict,
                     star: dict | None, now: tuple | None, n: int = 0) -> str:
    # a team that played every game of it would only say the record twice
    carried = (f" ({star['nickname']} went {rec(star)})"
               if star and rec(star) != rec(champ) else "")
    opener = turn(TIME_OPEN, n).format(ago=ago, city=city, month=month, year=year,
                                       record=rec(champ), star=carried)
    today = (f"This {month} they're {ordinal(now[0])} of {now[1]}." if now else "")
    return lines(opener, today, turn(TIME_ASK, n, 2))


def timemachine_score(now: tuple | None) -> float:
    """Evergreen, unless the city has since fallen a long way or is still on
    top — then the old month says something about this one."""
    if now and (now[0] <= 3 or now[0] > now[1] * 2 / 3):
        return 0.6
    return 0.45


# --- guess the city -----------------------------------------------------------

GUESS_OPEN = ["Guess the city 🕵️", "Name that city 🕵️", "Whose season is this? 🕵️",
              "Mystery city time 🕵️", "Can you name the city? 🕵️"]
GUESS_ASK = [
    "Reply with your guess. Answer in a couple of hours.",
    "Guesses below. We'll reveal it in a reply.",
    "Think you know? Reply before we reveal it.",
    "Drop your guess. The answer goes up later today.",
    "First right answer gets the bragging rights.",
]
GUESS_SCORE = 0.5


def guess_hook(clues: list, n: int = 0) -> str:
    return lines(turn(GUESS_OPEN, n), *[f"• {clue}" for clue in clues],
                 turn(GUESS_ASK, n, 2))


# --- the banner race ----------------------------------------------------------

BANNER_OPEN = [
    "{month} banner race, day {day}: {city} leads.",
    "{city} is on top of the {month} banner race with {left} to go.",
    "Day {day} of {month}, and it's {city} out in front.",
    "{month} banner watch: {city} sets the pace.",
    "{left} left in {month}. {city} has the lead.",
]
BANNER_ASK = [
    "Can anyone catch them?",
    "Is this one already over?",
    "Who finishes on top?",
    "Does {chaser} have a run in them?",
    "Locked up, or still a race?",
]
BANNER_WON = [
    "{city} wins the {month} {year} banner 🏆",
    "The {month} {year} banner goes to {city} 🏆",
    "{month} {year} belongs to {city} 🏆",
]
BANNER_NEXT = ["Who takes {next}?", "Who's your pick for {next}?",
               "{next} starts now. Who's got it?"]


def banner_hook(data: dict, n: int = 0) -> str:
    leader, chaser = data["leader"], data.get("runner_up")
    city, month = leader["city"], data["month_name"]
    board = f"{city} {rec(leader)} this month"
    if chaser:
        board += f" · {chaser['city']} {rec(chaser)}"
    if data["final"]:
        return lines(
            turn(BANNER_WON, n).format(city=city, month=month, year=data["year"]),
            f"{board}. Banner #{data['banner_number']} for {city} since {data['since']}.",
            turn(BANNER_NEXT, n).format(next=MONTH_NAMES[data["month"] % 12 + 1]))
    to_play = data["days"] - data["day"]
    left = f"{to_play} day{'' if to_play == 1 else 's'}"
    asks = BANNER_ASK if chaser else [a for a in BANNER_ASK if "{chaser}" not in a]
    return lines(
        turn(BANNER_OPEN, n).format(month=month, day=data["day"], city=city, left=left),
        board + ".",
        turn(asks, n, 2).format(chaser=chaser["city"] if chaser else ""))
