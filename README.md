# Banner Month

**Live site: [alexjf12.github.io/sports-win-index](https://alexjf12.github.io/sports-win-index/)** · **Bluesky: [@bannermonth.bsky.social](https://bsky.app/profile/bannermonth.bsky.social)**

Pick a team from each major US league (MLB, NBA, NHL, NFL) and see how good your month, or your year, has been, measured against the months that came before it.

This repo is the whole system: a daily scraper, the score data, and static pages that read it. No servers and no database; **the repo is the database**.

## The site

| Page | What it shows |
|---|---|
| [City Index](index.html) | Every city fields one team per league, ranked over the week, month and year, with race charts and the best "fandom" regardless of city |
| [My Teams](my-teams.html) | Any four picks: a running total, a tile per team, and a game-by-game log. Picks live in the URL, so any view can be shared |
| [Banners](banners.html) | A banner for every month since 2010, hung for the city with the best total, and who has hung the most |
| [Groups](groups.html) | Every combination of teams a city can field |
| [Blog](blog.html) | Every post the analysis jobs have made, newest first |
| [About](about.html) | How it works, for visitors |

## How the data gets here

[`scrape.yml`](.github/workflows/scrape.yml) runs every morning at **08:33 UTC** (3:33am Eastern, 4:33am in summer):

1. [`scrape_scores.py`](scrape_scores.py) pulls final scores from ESPN's public scoreboard API for **yesterday and the two days before**, so a failed run or a late game is picked up the next morning. Rows are deduplicated by game id, so re-scraping a complete day writes nothing.
2. [`aggregate_cities.py`](aggregate_cities.py) rebuilds `data/city_rankings.json`.
3. [`plan_posts.py`](plan_posts.py) picks and draws the day's two posts and files them into `content/posts/`.
4. Everything is committed back to the repo. If a league couldn't be fetched, what did arrive is still committed, the posts are skipped, and the run fails so an alert issue opens.

[`bluesky.yml`](.github/workflows/bluesky.yml) announces the posts later in the day (see [Bluesky](#bluesky)).

## Data

- Scores live in [`data/`](data/) as one CSV per league per year (`data/{league}/{year}/{league}_scores_{year}.csv`), from **January 2010**. `data/manifest.json` lists the years on disk so the browser knows what to fetch.
- Exhibitions (spring training, preseason, All-Star games) and postponed games are left out. NFL ties are stored with no winner. A few spring-training games ESPN labels as regular season are blocked by id (`MISLABELED_EXHIBITIONS`).
- Teams are stored under the abbreviation they use today, so a renamed franchise keeps its history (Chargers, Raiders, Rams, Nets, Marlins, A's). Teams that moved *and* renamed keep their old tag (Sonics, Coyotes, Thrashers), and old abbreviations that now belong to an unrelated team (Houston Oilers, original Winnipeg Jets) are skipped.
- [`teams.json`](teams.json) maps abbreviations to names, [`city_groups.json`](city_groups.json) defines each city's combinations, and [`my_teams.json`](my_teams.json) holds the default picks. Scraper design notes are in [`PLAN.md`](PLAN.md).

## Scoring

Every page shows one number, the **weighted index**. A win adds the league's points per game, a loss subtracts them, and a tie counts zero.

| League | Season games | Points per game |
|---|---|---|
| MLB | 162 | ±2.25 |
| NBA | 82 | ±3.17 |
| NHL | 82 | ±3.17 |
| NFL | 17 | ±6.96 |

An MLB game is worth `365 ÷ 162`. A league whose season is *k* times shorter gets `√k` times that: `365 ÷ 162 × √(162 ÷ season games)`. The square root is there because a record's distance from .500 grows with the square root of games played. Scaling by games alone made an NFL game worth ±21.5 and let football swamp the other leagues; with the root, a typical team-month moves the index by about the same amount in every league (±12–16).

## Posts

Each day gets two posts, and a post is never the same type as the one before it.

| Type | What it is | Built by |
|---|---|---|
| City of the day | One fandom's season against its past, drawn three ways | [`city_of_the_day.py`](city_of_the_day.py) |
| Record watch | A best or worst month, year or run on record | [`fandom_analysis.py`](fandom_analysis.py) + [`render_content.py`](render_content.py) |
| Hot & cold | The longest active winning and losing runs | [`post_types.py`](post_types.py) |
| Head to head | Two cities on the year, led by what their places in the standings hide (see below) | [`h2h_angles.py`](h2h_angles.py) + `post_types.py` |
| Time machine | This month in an earlier year: who won the banner, and where that city is now | `post_types.py` |
| Guess the city | A season chart with the name hidden; the answer follows about two hours later | `post_types.py` |
| Banner race | The month's leader after the 5th, 12th, 19th and 26th, and the champion once the month ends | [`banner_race.py`](banner_race.py) |

Every type is drafted each morning and scored for how much of a story it is today, scaled by how long since that type last ran, so a big story jumps the queue without taking over the feed. Nothing in the choice is random: replaying a date picks the same two posts. The wording lives in [`hooks.py`](hooks.py).

In a finding with several charts, the first chart is the one that proves the headline and carries it as its title; the rest are titled for what they add.

### Head to head

Two cities' places in the standings already say which has had the better year, so a head-to-head never asks that. It leads with the thing the standings hide, and [`h2h_angles.py`](h2h_angles.py) tests every pair whose teams played the night before (and every two neighbors in the standings) for six of them:

| Angle | The story | Lead chart |
|---|---|---|
| Comeback | The city ahead was far behind within the last four months and has only just gone past | Both years, with the day it was furthest back marked |
| Closing | The city behind has wiped out most of a big lead, and at the last 30 days' pace passes soon | Both years, the pace carried on to the day they cross |
| Level | One more win by one of the trailing city's teams would swap them | Both years |
| Leagues | Team for team, the city behind wins as many matchups, or the whole lead is one league ("take baseball out and Minnesota leads") | Each city's team in each league |
| History | The city ahead has rarely been ahead on this date since 2010 | The gap on this date in every year |
| Meetings | The city behind has won most of the games between them this year | Both years |

Each angle is scored for how far it overturns the standings: a comeback from 33rd past a city in 12th beats a shuffle at the foot of the table, and a split between 11th and 39th beats one between 2nd and 3rd. The score is marked down when the two didn't just play, when the last head-to-head told the same kind of story, and when either city was in one in the last two weeks (one city's surge past six others is one story, not six). The strongest pair and angle wins; on a night with nothing worth saying, the slot goes to another post type. The question at the end is one the numbers can't settle ("Minnesota fans: would you swap the Wild and Vikings for the Dodgers?").

## Blog

[`publish_blog.py`](publish_blog.py) files each post into `content/posts/<date>/` and writes the manifest [`blog.html`](blog.html) reads.

- **Every post is also a real page** (`content/posts/2026-11-28/record.html`) with the charts in the markup and the lead chart as its social card, so links unfurl.
- **Charts are kept for 90 days** (`--retain-days`). After that the post keeps its headline, numbers and page, and only the images go. `index.json` holds recent posts and `archive.json` the rest, so the feed's first load stays small.
- [`backfill_blog.py`](backfill_blog.py) rebuilds posts from git history.

## Bluesky

Posts go out on [@bannermonth.bsky.social](https://bsky.app/profile/bannermonth.bsky.social). [`share_bluesky.py`](share_bluesky.py) shares one post per run at **15:00 and 22:00 UTC**, with the chart attached at full size and the link in the text. Runs at 18:00 and 01:00 UTC post the answers to Guess the City. [`discovery.py`](discovery.py) adds up to three hashtags and a team's full name so sports feeds can find the post.

`content/posts/bluesky.json` records what has gone out. If a shared post's text, link, alt text or chart changes, the next run deletes the old share and posts the new one (`--keep-superseded` leaves the old one up).

To set it up, add `BLUESKY_HANDLE` and `BLUESKY_APP_PASSWORD` (an app password, not the account password) as repository secrets, then run the **Share to Bluesky** workflow by hand with `dry_run` on to check the login. Without the secrets, scheduled runs exit quietly.

## The look

There's no build step, so the shared brand (top bar, wordmark, color tokens) is a block of CSS copied into each page's `<style>`, plus [`blog.css`](blog.css) for the blog and post pages. Changing the wordmark means changing it in each page, in `blog.css`, and in `publish_blog.MARK` and `publish_blog.FAVICON`.

## Running locally

```
python3 -m http.server
```

Run it from the repo root, then open http://localhost:8000.

## Development

```
pip install -r requirements.txt            # requests, pandas, plotnine
python3 scrape_scores.py                   # the last three days (US/Eastern)
python3 scrape_scores.py --date 20260601   # one specific date
python3 aggregate_cities.py                # rebuild data/city_rankings.json
python3 plan_posts.py --dry-run            # which two posts the day would carry
python3 plan_posts.py                      # build them into content/posts/
python3 share_bluesky.py --dry-run         # what would go out (no credentials needed)
python3 -m pytest tests/                   # test suite (offline, fixture-based)
```

The scripts take `--date YYYYMMDD` to replay a day; the ones that draw charts also take `--no-images`.
