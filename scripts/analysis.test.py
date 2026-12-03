from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import analysis, db, standings, upsets


class Cursor:
    """Exercise the query shapes on an in-memory database without the project's MySQL."""

    def __init__(self, connection):
        self.cursor = connection.cursor()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cursor.close()

    def execute(self, sql, args=()):
        params = [value.isoformat(sep=" ", timespec="milliseconds") if isinstance(value, datetime) else value for value in args]
        self.cursor.execute(sql.replace("%s", "?").replace(" AS BINARY)", " AS BLOB)"), params)

    def __iter__(self):
        for row in self.cursor:
            values = dict(row)
            for key in ("played_at", "earliest", "latest", "synced_at"):
                if values.get(key):
                    values[key] = datetime.fromisoformat(values[key])
            yield values

    def fetchall(self):
        return list(self)

    def fetchone(self):
        return next(iter(self), None)


class Database:
    def __init__(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(
            """
            CREATE TABLE basketball_matches (
              id TEXT PRIMARY KEY, played_at TEXT NOT NULL,
              home_player TEXT COLLATE NOCASE, away_player TEXT COLLATE NOCASE,
              home_team TEXT, away_team TEXT, home_score INTEGER, away_score INTEGER, period_type TEXT
            );
            CREATE INDEX idx_played_at ON basketball_matches(played_at, id);
            CREATE INDEX idx_home_player_time ON basketball_matches(home_player, played_at, id);
            CREATE INDEX idx_away_player_time ON basketball_matches(away_player, played_at, id);
            CREATE INDEX idx_pair_time ON basketball_matches(home_player, away_player, played_at, id);
            CREATE TABLE match_sync_state (id INTEGER PRIMARY KEY, synced_at TEXT);
            """
        )

    def cursor(self, _=None):
        return Cursor(self.connection)

    def insert(self, rows):
        self.connection.executemany(
            "INSERT INTO basketball_matches VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows,
        )


def match(id, date, home="Melo", away="Ray", teams=("Lakers", "Knicks"), scores=(90, 85)):
    return (id, date.isoformat(sep=" ", timespec="milliseconds"), home, away, *teams, *scores, None)


def all_matches(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT * FROM basketball_matches ORDER BY played_at DESC, id DESC")
        return [db.serialize_match(row) for row in cursor]


def test_cursor_keeps_tied_timestamps_and_pair_orientation():
    store = Database()
    stamp = datetime(2026, 12, 1, 17)
    rows = [
        match(f"{i:03}", stamp, "Melo", "Ray") if i % 2 else
        match(f"{i:03}", stamp, "Ray", "Melo", ("Knicks", "Lakers"))
        for i in range(61)
    ]
    rows.extend([match("ray-lower", stamp, away="ray"), match("self", stamp, away="Melo")])
    store.insert(rows)
    scope = analysis.parse_scope({"view": "matchup", "player": "Melo", "opponent": "Ray"})
    cursor = None
    ids = []
    lengths = []
    while True:
        page = analysis.match_page(store, scope, cursor)
        lengths.append(len(page["matches"]))
        ids += [row["id"] for row in page["matches"]]
        cursor = analysis.parse_cursor(page["next_cursor"])
        if cursor is None:
            break
    assert lengths == [24, 24, 13]
    assert ids == [f"{i:03}" for i in reversed(range(61))]
    summary = analysis._summarize(store, scope)
    assert summary["pair_stats"]["closeGames"] == 61
    assert summary["pair_stats"]["wins"] == 30
    assert len(summary["combinations"]) == 1
    player_scope = analysis.parse_scope({"view": "player", "player": "Melo"})
    player_rows = analysis._summarize(store, player_scope)
    assert player_rows["count"] == 63
    assert sum(row["p"] for row in player_rows["rivals"]) == 63


def test_session_boundaries_and_full_standings_parity():
    store = Database()
    dates = [datetime(2026, 12, 1, 14) + timedelta(hours=hour) for hour in (0, 1, 7, 8, 14, 24, 31, 32)]
    rows = [
        match(str(i), stamp, "Melo" if i % 2 else "Ray", "Jason", ("Denver", "Nets"), (90, 75 + 4 * i))
        for i, stamp in enumerate(dates)
    ]
    rows.append(match("other-at-same-time", dates[0], "Melo", "Ray", ("Warriors", "Nets"), (100, 104)))
    store.insert(rows)
    all_scope = analysis.parse_scope({})
    whole = analysis._summarize(store, all_scope)
    legacy = all_matches(store)
    assert whole["players_standings"] == standings.compute_player_standings(legacy)
    assert whole["teams_standings"] == standings.compute_team_standings(legacy)
    scope = analysis.parse_scope({"day": "2026-12-02", "days": "7", "session": "6"})
    selected = analysis._summarize(store, scope)
    page = analysis.match_page(store, scope)
    assert selected["count"] == 6
    assert [row["id"] for row in page["matches"]] == ["6", "5", "2", "1", "other-at-same-time", "0"]
    assert sum(row["count"] for row in selected["sessions"]) == 8


def test_cache_keeps_a_no_change_sync_and_refreshes_after_an_insert():
    store = Database()
    stamp = datetime(2026, 12, 1, 17)
    analysis.invalidate_cache()
    store.insert([match("first", stamp)])
    scope = analysis.parse_scope({})
    first = analysis.analysis_view(store, scope)
    assert first["count"] == 1
    assert first["last_synced_at"] is None
    store.connection.execute("INSERT INTO match_sync_state VALUES (1, '2026-12-01 23:00:00.000')")
    unchanged = analysis.analysis_view(store, scope)
    assert unchanged["players_standings"] is first["players_standings"]
    assert unchanged["last_synced_at"] == "2026-12-01T23:00:00.000Z"
    store.insert([match("new", stamp)])
    store.connection.execute("INSERT INTO match_sync_state VALUES (2, '2026-12-01 23:01:00.000')")
    changed = analysis.analysis_view(store, scope)
    assert changed["count"] == 2
    assert [row["id"] for row in changed["matches"]] == ["new", "first"]
    analysis.invalidate_cache()


def test_upset_rounds_use_only_strictly_earlier_head_to_head_results():
    store = Database()
    stamp = datetime(2026, 12, 1, 1)
    store.insert([
        match("a1", stamp, "Melo", "Ray"),
        match("b1", stamp, "Ray", "Melo"),
        match("a2", stamp + timedelta(minutes=30), "Ray", "Melo"),
        match("b2", stamp + timedelta(minutes=30), "A", "B"),
        match("a3", stamp + timedelta(hours=1), "Melo", "Ray"),
        match("b3", stamp + timedelta(hours=1), "A", "B"),
        match("a4", stamp + timedelta(hours=2), "Melo", "Ray", scores=(85, 85)),
        match("b4", stamp + timedelta(hours=2), "A", "B"),
        match("a5", stamp + timedelta(hours=3), "Melo", "Ray", scores=(85, 90)),
        match("b5", stamp + timedelta(hours=3), "A", "B"),
        match("single-favorite", stamp + timedelta(hours=4), "A", "B"),
        match("single-upset", stamp + timedelta(hours=5), "B", "A"),
        match("a7", stamp + timedelta(hours=6), "Melo", "Ray"),
        match("b7", stamp + timedelta(hours=6), "B", "A"),
        match("a8", stamp + timedelta(hours=7), "B", "A"),
        match("b8", stamp + timedelta(hours=7), "C", "D"),
    ])
    analysis.invalidate_cache()
    try:
        result = analysis.analysis_view(store, analysis.parse_scope({"view": "upsets"}))
        ordered = result["rounds"][::-1]
        assert [group["status"] for group in ordered] == [
            "unknown", "unknown", "upset", "no_upset", "no_upset", "no_upset", "upset", "upset", "upset",
        ]
        assert [group["result"] for group in ordered] == [
            "unknown", "unknown", "one_upset", "no_upset", "no_upset", "no_upset", "one_upset",
            "two_upsets", "upset_pending",
        ]
        assert len(ordered[5]["matches"]) == len(ordered[6]["matches"]) == 1
        assert result["upset_summary"]["round_counts"] == {"unknown": 2, "upset": 4, "no_upset": 3}
        assert result["upset_summary"]["round_result_counts"] == {
            "unknown": 2, "one_upset": 2, "no_upset": 3, "two_upsets": 1, "upset_pending": 1,
        }
        assert result["upset_summary"]["forecast"]["baseline"] == {"upsets": 4, "samples": 7}
        assert [row["prior_games"] for row in ordered[0]["matches"]] == [0, 0]
        tied_rate = ordered[1]["matches"][0]
        assert tied_rate["home_rate"] == tied_rate["away_rate"] == 0.5
        upset = ordered[2]["matches"][0]
        assert (upset["home_rate"], upset["away_rate"], upset["status"]) == (1 / 3, 2 / 3, "upset")
        assert ordered[4]["matches"][0]["prior_games"] == 5
        assert ordered[4]["matches"][0]["home_rate"] == 2 / 5
        cutoff = int((stamp + timedelta(hours=2) - analysis.EPOCH).total_seconds() * 1000)
        scope = analysis.parse_scope({"view": "upsets", "from": str(cutoff), "to": str(cutoff)})
        selected = analysis.analysis_view(store, scope)
        assert selected["upset_summary"]["round_counts"] == {"no_upset": 1}
        assert selected["rounds"][0]["matches"][0]["prior_games"] == 4
        prediction = selected["upset_summary"]["forecast"]
        assert prediction["baseline"] == {"upsets": 1, "samples": 2}
        assert prediction["streak"] == 1
        assert prediction["conditional"] == {"upsets": 0, "samples": 0}
    finally:
        analysis.invalidate_cache()


def test_upset_page_keeps_pairs_together_and_honors_session_filter():
    store = Database()
    start = datetime(2026, 11, 30, 22)
    store.insert([
        match(f"{group}-{side}", start + timedelta(minutes=20 * group),
              "Melo" if side == 0 else "A", "Ray" if side == 0 else "B")
        for group in range(30) for side in range(2)
    ])
    analysis.invalidate_cache()
    try:
        scope = analysis.parse_scope({"view": "upsets", "day": "2026-12-01", "session": "all"})
        result = analysis.analysis_view(store, scope)
        assert result["count"] == 30
        assert len(result["rounds"]) == 24
        next_page = analysis.match_page(store, scope, analysis.parse_cursor(result["next_cursor"]))
        assert len(next_page["rounds"]) == 6 and next_page["next_cursor"] is None
        rounds = result["rounds"] + next_page["rounds"]
        assert len({group["date"] for group in rounds}) == 30
        assert all(len(group["matches"]) == 2 for group in rounds)
        by_session = analysis.parse_scope({"view": "upsets", "day": "2026-12-01", "session": "5"})
        result = analysis.analysis_view(store, by_session)
        assert result["count"] == 6
        assert result["rounds"][-1]["matches"][0]["prior_games"] == 24
    finally:
        analysis.invalidate_cache()


def test_upset_forecast_resets_on_league_day_and_counts_quiet_days():
    start = datetime(2026, 11, 30, 22)
    rounds = [
        upsets.Round(start + timedelta(hours=hour), status, []) for hour, status in (
            (0, "no_upset"), (8, "no_upset"), (16, "no_upset"),
            (24, "upset"), (32, "no_upset"), (40, "incomplete"),
            (48, "unknown"), (56, "no_upset"), (64, "no_upset"),
            (72, "no_upset"),
        )
    ]
    result = upsets.summarize(rounds[-1:], rounds, analysis._session)["forecast"]
    assert result["day_counts"] == {"no_upset": 1, "upset": 1, "unknown": 1}
    assert result["baseline"] == {"upsets": 0, "samples": 5}
    assert result["conditional"] == {"upsets": 0, "samples": 1}
    assert result["day_status"] == "no_upset"
    assert result["streak"] == 1
    assert result["league_day"] == "2026-12-04"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
