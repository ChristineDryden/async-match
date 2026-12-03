from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache

import pymysql
from pymysql.cursors import DictCursor, SSDictCursor

from server.config import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS basketball_matches (
  id VARCHAR(32) NOT NULL,
  played_at DATETIME(3) NOT NULL,
  home_player VARCHAR(128) NOT NULL,
  away_player VARCHAR(128) NOT NULL,
  home_team VARCHAR(128) NOT NULL,
  away_team VARCHAR(128) NOT NULL,
  home_score SMALLINT NOT NULL,
  away_score SMALLINT NOT NULL,
  period_type VARCHAR(32) NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_played_at (played_at),
  KEY idx_home_player_time (home_player, played_at),
  KEY idx_away_player_time (away_player, played_at),
  KEY idx_pair_time (home_player, away_player, played_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

USERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INT NOT NULL AUTO_INCREMENT,
  username VARCHAR(64) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

SYNC_SCHEMA = """
CREATE TABLE IF NOT EXISTS match_sync_state (
  id TINYINT NOT NULL,
  synced_at DATETIME(3) NOT NULL,
  PRIMARY KEY (id)
) ENGINE=InnoDB
"""


def connect(with_db: bool = True):
    kwargs = {
        "host": DB["host"],
        "port": DB["port"],
        "user": DB["user"],
        "password": DB["password"],
        "charset": DB["charset"],
        "autocommit": True,
        "cursorclass": DictCursor,
        "connect_timeout": 15,
    }
    if with_db:
        kwargs["database"] = DB["database"]
    return pymysql.connect(**kwargs)


@lru_cache(maxsize=1)
def init_schema() -> None:
    conn = connect(with_db=False)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{DB['database']}` "
                "DEFAULT CHARACTER SET utf8mb4"
            )
            cur.execute(f"USE `{DB['database']}`")
            cur.execute(SCHEMA)
            cur.execute(USERS_SCHEMA)
            cur.execute(SYNC_SCHEMA)
            cur.execute("SHOW INDEX FROM basketball_matches")
            existing = {index["Key_name"] for index in cur.fetchall()}
            for name, columns in (
                ("idx_home_player_time", "home_player, played_at"),
                ("idx_away_player_time", "away_player, played_at"),
                ("idx_pair_time", "home_player, away_player, played_at"),
            ):
                if name not in existing:
                    try:
                        cur.execute(f"ALTER TABLE basketball_matches ADD INDEX {name} ({columns})")
                    except pymysql.err.OperationalError as exc:
                        if exc.args[0] != 1061:  # Another worker created the index.
                            raise
    finally:
        conn.close()


def find_user(username: str) -> dict | None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, password_hash FROM users WHERE username = %s",
                (username,),
            )
            return cur.fetchone()
    finally:
        conn.close()


def insert_user(username: str, password_hash: str) -> bool:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                (username, password_hash),
            )
            return True
    except pymysql.err.IntegrityError:
        return False
    finally:
        conn.close()


def user_count() -> int:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM users")
            row = cur.fetchone()
            return int(row["n"]) if row else 0
    finally:
        conn.close()


def _utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def read_latest_played_at(conn) -> datetime | None:
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(played_at) AS latest FROM basketball_matches")
        row = cur.fetchone()
        latest = row["latest"] if row else None
        if latest is None:
            return None
        if latest.tzinfo is None:
            latest = latest.replace(tzinfo=timezone.utc)
        return latest.astimezone(timezone.utc)


def latest_played_at() -> datetime | None:
    with connect() as conn:
        return read_latest_played_at(conn)


def read_sync_time(conn) -> str | None:
    with conn.cursor() as cur:
        cur.execute("SELECT synced_at FROM match_sync_state WHERE id = 1")
        row = cur.fetchone()
        return _iso(row["synced_at"]) if row else None


def last_synced_at() -> str | None:
    with connect() as conn:
        return read_sync_time(conn)


def read_match_state(conn) -> tuple[str | None, str | None]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, synced_at FROM match_sync_state WHERE id IN (1, 2)")
        times = {row["id"]: _iso(row["synced_at"]) for row in cur.fetchall()}
    # Row 1 records every successful sync. Row 2 versions the data for cached summaries.
    return times.get(1), times.get(2)


def acquire_match_sync_lock(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT GET_LOCK(CONCAT('async-match:sync:', SHA1(DATABASE())), 0) AS acquired")
        result = cur.fetchone()["acquired"]
    if result is None:
        raise RuntimeError("无法获取比赛同步锁")
    return result == 1


def save_match_sync(conn, matches: list[dict], parse_match_time) -> tuple[int, int]:
    sql = """
        INSERT IGNORE INTO basketball_matches (
          id, played_at, home_player, away_player, home_team, away_team,
          home_score, away_score, period_type
        ) VALUES (
          %(id)s, %(played_at)s, %(home_player)s, %(away_player)s,
          %(home_team)s, %(away_team)s, %(home_score)s, %(away_score)s,
          %(period_type)s
        )
    """
    rows = []
    for match in matches:
        played = parse_match_time(match.get("date"))
        if played is None:
            continue
        rows.append(
            {
                "id": str(match["id"]),
                "played_at": _utc_naive(played),
                "home_player": match["home_player"],
                "away_player": match["away_player"],
                "home_team": match["home_team"],
                "away_team": match["away_team"],
                "home_score": int(match["home_score"]),
                "away_score": int(match["away_score"]),
                "period_type": match.get("period_type"),
            }
        )
    conn.begin()
    with conn.cursor() as cur:
        inserted = cur.executemany(sql, rows) if rows else 0
        states = "(1, UTC_TIMESTAMP(3)), (2, UTC_TIMESTAMP(3))" if inserted else "(1, UTC_TIMESTAMP(3))"
        cur.execute(
            f"""
            INSERT INTO match_sync_state (id, synced_at) VALUES {states}
            ON DUPLICATE KEY UPDATE synced_at =
                GREATEST(TIMESTAMPADD(MICROSECOND, IF(id = 2, 1000, 0), synced_at), UTC_TIMESTAMP(3))
            """
        )
    conn.commit()
    return inserted, len(rows) - inserted


MATCH_COLUMNS = """
    id, played_at, home_player, away_player, home_team, away_team,
    home_score, away_score, period_type
"""


def serialize_match(row: dict) -> dict:
    return {
        "id": row["id"],
        "date": _iso(row["played_at"]),
        "home_player": row["home_player"],
        "away_player": row["away_player"],
        "home_team": row["home_team"],
        "away_team": row["away_team"],
        "home_score": row["home_score"],
        "away_score": row["away_score"],
        "period_type": row["period_type"],
    }


def list_matches() -> list[dict]:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {MATCH_COLUMNS}
                FROM basketball_matches
                ORDER BY played_at DESC, id DESC
                """
            )
            return [serialize_match(row) for row in cur.fetchall()]
    finally:
        conn.close()


def stream_matches(conn, filters: list[tuple[str, tuple]]):
    sql = " UNION ALL ".join(
        f"SELECT {MATCH_COLUMNS} FROM basketball_matches WHERE {where}" for where, _ in filters
    )
    params = tuple(arg for _, args in filters for arg in args)
    with conn.cursor(SSDictCursor) as cur:
        cur.execute(f"{sql} ORDER BY played_at, id", params)
        yield from cur


def match_count(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM basketball_matches")
        return int(cur.fetchone()["n"])
