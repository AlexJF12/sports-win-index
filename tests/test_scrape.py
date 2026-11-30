"""Tests for scrape_scores.py, run entirely against saved ESPN JSON
fixtures in tests/fixtures/ — never against the live API.

Fixture inventory (real payloads, edge case each was chosen for):
    mlb_20260710.json  full 14-game slate + one Postponed game whose
                       status.type.state is "post" (the case the
                       completed-check fix exists for)
    nba_20260115.json  NBA in-season slate
    nhl_20260122.json  contains Final/OT and Final/SO games
    nfl_20220911.json  contains the IND-HOU 20-20 tie
    nfl_20260710.json  off-season, empty events array
    mlb_20260425.json  COL@NYM postponed
    mlb_20260426.json  COL@NYM doubleheader (the makeup)
    mlb_20260226.json  spring training day (season.type == 1, all skipped)
    nba_20260215_allstar.json       NBA All-Star Game (comp type ALLSTAR,
                                     isActive == False placeholder teams)
    nhl_20250212_4nations.json      4 Nations Face-Off (comp type QRR, real
                                     national teams but not franchise games)
    nfl_19951209_oilers_collision.json   Houston Oilers (HOU, id 10) game,
                                          which must be excluded, alongside an
                                          unrelated game that must survive
    nhl_19950120_jets_collision.json     original Winnipeg Jets (WPG, id 24)
                                          game, excluded, alongside an
                                          unrelated game that must survive
    nhl_19950115_padded_abbr.json   abbreviation field itself has trailing
                                     whitespace ("LA  ", "TB  ")
    nfl_20120129_old_probowl_format.json   pre-2015 Pro Bowl: competition
                                     type "STD" (not caught by the ALLSTAR/
                                     QRR check), placeholder "AFC"/"NFC"
                                     teams with team.name == None
    nfl_20101010_rebranded_teams.json   real 2010 games for the Rams (STL),
                                     Redskins (WSH), and Raiders/Chargers
                                     (OAK/SD) — team.isActive is False for
                                     all of them today since each has since
                                     relocated or renamed, but team.name is
                                     still populated ("Rams", "Redskins",
                                     etc.); these must NOT be dropped
"""

import csv
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import copy

import scrape_scores
from scrape_scores import (
    CSV_FIELDS,
    append_rows,
    flatten_completed_games,
    lookback_dates,
    validate_date,
    yesterday_eastern,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name):
    with open(FIXTURES / name) as f:
        return json.load(f)


# --- flatten_completed_games -------------------------------------------------

def test_full_slate_winners_match_scores():
    rows = flatten_completed_games(load_fixture("mlb_20260710.json"), "mlb", "20260710")
    assert len(rows) == 14  # 15 events, one postponed
    for row in rows:
        assert row["date"] == "20260710"
        assert row["league"] == "mlb"
        assert row["away_score"] >= 0 and row["home_score"] >= 0
        expected_winner = (
            row["home_team"] if row["home_score"] > row["away_score"] else row["away_team"]
        )
        assert row["winner"] == expected_winner
    assert len({r["game_id"] for r in rows}) == 14


def test_postponed_game_with_post_state_is_skipped():
    # The MIL@PIT postponement has status.type.state == "post" but
    # completed == false — checking state alone would have written it.
    rows = flatten_completed_games(load_fixture("mlb_20260710.json"), "mlb", "20260710")
    matchups = {(r["away_team"], r["home_team"]) for r in rows}
    assert ("MIL", "PIT") not in matchups
    assert ("PIT", "MIL") not in matchups


def test_postponed_game_skipped_col_nym():
    rows = flatten_completed_games(load_fixture("mlb_20260425.json"), "mlb", "20260425")
    assert len(rows) == 14  # 15 events, COL@NYM postponed
    for row in rows:
        assert {row["away_team"], row["home_team"]} != {"COL", "NYM"}


def test_doubleheader_produces_two_rows():
    rows = flatten_completed_games(load_fixture("mlb_20260426.json"), "mlb", "20260426")
    dh = [r for r in rows if {r["away_team"], r["home_team"]} == {"COL", "NYM"}]
    assert len(dh) == 2
    assert dh[0]["game_id"] != dh[1]["game_id"]


def test_nfl_tie_has_empty_winner():
    rows = flatten_completed_games(load_fixture("nfl_20220911.json"), "nfl", "20220911")
    tie = [r for r in rows if {r["away_team"], r["home_team"]} == {"IND", "HOU"}]
    assert len(tie) == 1
    assert tie[0]["away_score"] == 20 and tie[0]["home_score"] == 20
    assert tie[0]["winner"] == ""
    # every other game that day had a winner
    assert all(r["winner"] for r in rows if r is not tie[0])


def test_ot_and_so_markers_preserved():
    rows = flatten_completed_games(load_fixture("nhl_20260122.json"), "nhl", "20260122")
    statuses = {r["status"] for r in rows}
    assert "Final/OT" in statuses
    assert "Final/SO" in statuses
    assert "Final" in statuses


def test_nba_slate():
    rows = flatten_completed_games(load_fixture("nba_20260115.json"), "nba", "20260115")
    assert len(rows) == 9
    assert all(r["winner"] for r in rows)


def test_preseason_games_are_skipped():
    # 16 completed spring-training games, all season.type == 1 — exhibitions
    # must not count as wins
    payload = load_fixture("mlb_20260226.json")
    assert len(payload["events"]) == 16
    assert flatten_completed_games(payload, "mlb", "20260226") == []


def test_off_season_empty():
    assert flatten_completed_games(load_fixture("nfl_20260710.json"), "nfl", "20260710") == []


def test_malformed_events_are_skipped_not_fatal():
    events = load_fixture("mlb_20260710.json")["events"]
    good_event = next(
        e for e in events
        if e["competitions"][0]["status"]["type"].get("completed")
    )
    payload = {
        "events": [
            {},  # no competitions at all
            {"competitions": [{"status": {"type": {"completed": True}}, "competitors": []}]},
            good_event,
        ]
    }
    rows = flatten_completed_games(payload, "mlb", "20260710")
    assert len(rows) == 1


def test_no_events_key():
    assert flatten_completed_games({}, "mlb", "20260710") == []


# --- exhibitions and abbreviation collisions --------------------------------

def test_allstar_game_is_skipped():
    # NBA All-Star Game: competition type "ALLSTAR", placeholder teams
    # (Team Stars, Team World) with isActive == False
    rows = flatten_completed_games(
        load_fixture("nba_20260215_allstar.json"), "nba", "20260215"
    )
    assert rows == []


def test_best_on_best_tournament_is_skipped():
    # 4 Nations Face-Off: competition type "QRR", real national teams
    # (isActive == True) that still aren't franchise games
    rows = flatten_completed_games(
        load_fixture("nhl_20250212_4nations.json"), "nhl", "20250212"
    )
    assert rows == []


def test_defunct_franchise_collision_is_skipped_others_kept():
    # Houston Oilers (id 10) used "HOU", which today belongs to the
    # unrelated Texans (id 34) — must be excluded, but the same day's
    # unrelated Raiders/Steelers game should still come through
    rows = flatten_completed_games(
        load_fixture("nfl_19951209_oilers_collision.json"), "nfl", "19951209"
    )
    assert len(rows) == 1
    assert {rows[0]["away_team"], rows[0]["home_team"]} == {"PIT", "CIN"}


def test_original_jets_collision_is_skipped_others_kept():
    # Original Winnipeg Jets (id 24) used "WPG", which today belongs to the
    # unrelated current Jets (id 28) — must be excluded, but the same day's
    # unrelated Blackhawks/Red Wings game should still come through
    rows = flatten_completed_games(
        load_fixture("nhl_19950120_jets_collision.json"), "nhl", "19950120"
    )
    assert len(rows) == 1
    assert {rows[0]["away_team"], rows[0]["home_team"]} == {"CHI", "DET"}


def test_padded_abbreviations_are_stripped():
    # Some older ESPN records carry trailing whitespace in the abbreviation
    # field itself (not just displayName) — must not leak into the CSV
    rows = flatten_completed_games(
        load_fixture("nhl_19950115_padded_abbr.json"), "nhl", "19950115"
    )
    assert len(rows) == 1
    assert rows[0]["away_team"] == "TB"
    assert rows[0]["home_team"] == "LA"


def test_old_probowl_format_is_skipped():
    # Before ESPN labeled the Pro Bowl as competition type "ALLSTAR" (2015+),
    # it used the ordinary "STD" type with placeholder "AFC"/"NFC" teams
    # (team.name == None) — not caught by the ALLSTAR/QRR check, so this
    # relies on the placeholder-team check alone
    rows = flatten_completed_games(
        load_fixture("nfl_20120129_old_probowl_format.json"), "nfl", "20120129"
    )
    assert rows == []


def test_renamed_franchises_are_retagged_to_current_abbreviation():
    # Same 2010 slate, checked through the public entry point: the Rams (id
    # 14), Chargers (id 24) and Raiders (id 13) must land under the
    # abbreviations a fan can actually pick today, not STL/SD/OAK
    rows = flatten_completed_games(
        load_fixture("nfl_20101010_rebranded_teams.json"), "nfl", "20101010"
    )
    abbrs = {a for r in rows for a in (r["away_team"], r["home_team"])}
    assert {"LAR", "LAC", "LV"} <= abbrs
    assert not ({"STL", "SD", "OAK"} & abbrs)
    # the winner column has to be rewritten too, or it stops matching a team
    rams = next(r for r in rows if "LAR" in (r["away_team"], r["home_team"]))
    assert rams["winner"] == "DET"  # Lions won 44-6; unrenamed side unaffected
    raiders = next(r for r in rows if "LV" in (r["away_team"], r["home_team"]))
    assert raiders["winner"] in ("LV", "LAC", "")


def test_renamed_franchise_map_does_not_leak_across_leagues():
    # NFL id 24 is the Chargers, NHL id 24 is the Coyotes — a flat id map
    # would rewrite Coyotes games to "LAC"
    rows = flatten_completed_games(
        load_fixture("nhl_19950115_padded_abbr.json"), "nhl", "19950115"
    )
    abbrs = {a for r in rows for a in (r["away_team"], r["home_team"])}
    assert not ({"LAC", "LAR", "LV", "BKN", "MIA", "ATH"} & abbrs)


def test_rebranded_teams_own_history_is_kept():
    # team.isActive is False today for the Rams (STL), Redskins (WSH), and
    # Raiders/Chargers (OAK/SD) 2010 snapshots, since each franchise has
    # since relocated or renamed — but these are real completed games for
    # real teams (team.name is populated), not placeholders, and must not
    # be silently dropped the way a naive isActive check would drop them.
    # (Renamed sides come back under today's abbreviation; see
    # test_renamed_franchises_are_retagged_to_current_abbreviation.)
    rows = flatten_completed_games(
        load_fixture("nfl_20101010_rebranded_teams.json"), "nfl", "20101010"
    )
    matchups = {frozenset((r["away_team"], r["home_team"])) for r in rows}
    assert len(rows) == 4
    assert frozenset({"DET", "LAR"}) in matchups
    assert frozenset({"WSH", "GB"}) in matchups  # WSH kept its abbreviation
    assert frozenset({"LV", "LAC"}) in matchups
    assert frozenset({"BUF", "JAX"}) in matchups


# --- append_rows / dedupe ----------------------------------------------------

SAMPLE_ROWS = [
    {
        "date": "20260710", "league": "mlb", "game_id": "1",
        "away_team": "AAA", "away_score": 1, "home_team": "BBB", "home_score": 2,
        "winner": "BBB", "status": "Final",
    },
    {
        "date": "20260710", "league": "mlb", "game_id": "2",
        "away_team": "CCC", "away_score": 3, "home_team": "DDD", "home_score": 0,
        "winner": "CCC", "status": "Final",
    },
]


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def test_append_creates_file_with_header(tmp_path):
    path = tmp_path / "mlb_scores.csv"
    assert append_rows(str(path), SAMPLE_ROWS) == 2
    rows = read_csv(path)
    assert len(rows) == 2
    assert list(rows[0].keys()) == CSV_FIELDS


def test_rerun_is_idempotent(tmp_path):
    path = tmp_path / "mlb_scores.csv"
    append_rows(str(path), SAMPLE_ROWS)
    assert append_rows(str(path), SAMPLE_ROWS) == 0
    assert len(read_csv(path)) == 2


def test_appends_only_new_game_ids(tmp_path):
    path = tmp_path / "mlb_scores.csv"
    append_rows(str(path), SAMPLE_ROWS[:1])
    assert append_rows(str(path), SAMPLE_ROWS) == 1  # game_id 1 already present
    assert [r["game_id"] for r in read_csv(path)] == ["1", "2"]


def test_empty_rows_write_nothing(tmp_path):
    path = tmp_path / "mlb_scores.csv"
    assert append_rows(str(path), []) == 0
    assert not path.exists()


def test_duplicate_game_id_within_one_batch_keeps_first(tmp_path):
    # ESPN's scoreboard endpoint occasionally lists the same completed game
    # again under a later date's query (observed for extra-innings MLB games
    # up to 22 days after the fact) — a caller that batches several days'
    # rows before a single append_rows call (as backfill.py's chunked writes
    # do) must not end up with two rows for the same game_id. Only
    # load_existing_game_ids (checked against what's already on disk) can't
    # catch this, since neither copy is on disk yet within the same call.
    path = tmp_path / "mlb_scores.csv"
    rows = [
        {**SAMPLE_ROWS[0], "date": "20260710"},
        {**SAMPLE_ROWS[0], "date": "20260711"},  # same game_id, later date
    ]
    assert append_rows(str(path), rows) == 1
    kept = read_csv(path)
    assert len(kept) == 1
    assert kept[0]["date"] == "20260710"  # first occurrence wins


# --- date handling -----------------------------------------------------------

def test_validate_date_accepts_yyyymmdd():
    assert validate_date("20260710") == "20260710"


@pytest.mark.parametrize("bad", ["2026-07-10", "20261301", "20260732", "yesterday", "2026071"])
def test_validate_date_rejects_bad_input(bad):
    with pytest.raises(SystemExit):
        validate_date(bad)


def test_yesterday_eastern():
    reference = datetime(2026, 7, 15, 5, 0, tzinfo=ZoneInfo("America/New_York"))
    assert yesterday_eastern(reference) == "20260714"


def test_yesterday_eastern_crosses_month_boundary():
    reference = datetime(2026, 7, 1, 5, 0, tzinfo=ZoneInfo("America/New_York"))
    assert yesterday_eastern(reference) == "20260630"


# --- mislabeled exhibitions ---------------------------------------------------

def test_mislabeled_spring_training_game_is_skipped():
    # ESPN labels some spring-training games as regular season (type 2, STD),
    # so only their id identifies them; one is dressed onto a real event here
    payload = load_fixture("mlb_20260710.json")
    real_id = flatten_completed_games(payload, "mlb", "20260710")[0]["game_id"]
    real = next(e for e in payload["events"] if e["id"] == real_id)
    spring = copy.deepcopy(real)
    spring["id"] = "400933120"  # 2017-03-09 DET @ NYM, a 5-5 spring tie
    payload["events"].append(spring)
    ids = {r["game_id"] for r in flatten_completed_games(payload, "mlb", "20260710")}
    assert "400933120" not in ids
    assert real_id in ids  # the real game it was copied from stays


def test_mislabeled_ids_do_not_leak_across_leagues():
    payload = load_fixture("nba_20260115.json")
    payload["events"][0]["id"] = "400933120"
    ids = {r["game_id"] for r in flatten_completed_games(payload, "nba", "20260115")}
    assert "400933120" in ids


# --- lookback ----------------------------------------------------------------

def test_lookback_dates_end_yesterday_oldest_first():
    reference = datetime(2026, 7, 15, 3, 33, tzinfo=ZoneInfo("America/New_York"))
    assert lookback_dates(3, reference) == ["20260712", "20260713", "20260714"]


def test_lookback_dates_cross_month_boundary():
    reference = datetime(2026, 7, 2, 3, 33, tzinfo=ZoneInfo("America/New_York"))
    assert lookback_dates(3, reference) == ["20260629", "20260630", "20260701"]


def test_partial_failure_keeps_what_succeeded_and_exits_nonzero(tmp_path, monkeypatch):
    # One league failing on one day must not cost the other leagues' rows:
    # they are written, every day in the window is still tried, and the exit
    # code is non-zero so the workflow raises its alert
    calls = []

    def fake_fetch(sport, league, date):
        calls.append((league, date))
        if league == "nba" and date == "20260709":
            raise RuntimeError("ESPN down")
        if league == "mlb" and date == "20260710":
            return load_fixture("mlb_20260710.json")
        return {"events": []}

    monkeypatch.setattr(scrape_scores, "fetch_scoreboard", fake_fetch)
    monkeypatch.setattr(scrape_scores, "lookback_dates", lambda days: ["20260709", "20260710"])
    monkeypatch.setattr("sys.argv", ["scrape_scores.py", "--data-dir", str(tmp_path)])
    with pytest.raises(SystemExit) as exit_info:
        scrape_scores.main()
    assert exit_info.value.code == 1
    assert [d for _, d in calls] == ["20260709"] * 4 + ["20260710"] * 4  # oldest day first
    with open(tmp_path / "mlb" / "2026" / "mlb_scores_2026.csv", newline="") as f:
        assert len(list(csv.DictReader(f))) == 14


def test_explicit_date_scrapes_only_that_day(tmp_path, monkeypatch):
    dates = []
    monkeypatch.setattr(scrape_scores, "fetch_scoreboard",
                        lambda sport, league, date: dates.append(date) or {"events": []})
    monkeypatch.setattr("sys.argv", ["scrape_scores.py", "--date", "20190320",
                                     "--data-dir", str(tmp_path)])
    scrape_scores.main()
    assert set(dates) == {"20190320"}
