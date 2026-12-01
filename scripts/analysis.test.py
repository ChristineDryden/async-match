from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import analysis, db, standings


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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
