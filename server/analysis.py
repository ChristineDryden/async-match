from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from itertools import groupby, islice
from operator import attrgetter
from threading import Lock
from time import monotonic

from server import db, standings, upsets

PAGE_SIZE = 24
SESSION_KEYS = ("4", "5", "6")
EPOCH = datetime(1970, 1, 1)
BEIJING = timedelta(hours=8)
DAY = timedelta(days=1)
SESSION_LENGTH = timedelta(hours=8)


@dataclass(frozen=True)
class Window:
    start: datetime | None = None
    end: datetime | None = None
    league_days: int = 0
    session: str | None = None

    def predicates(self, selected: bool) -> tuple[str, tuple]:
        if selected and self.session and self.start:
            start = self.start + SESSION_LENGTH * SESSION_KEYS.index(self.session)
            starts = [start + DAY * day for day in range(self.league_days)]
            return (
                " OR ".join("(played_at >= %s AND played_at < %s)" for _ in starts),
                tuple(bound for start in starts for bound in (start, start + SESSION_LENGTH)),
            )
        clauses = []
        params = []
        if self.start is not None:
            clauses.append("played_at >= %s")
            params.append(self.start)
        if self.end is not None:
            clauses.append("played_at < %s" if self.league_days else "played_at <= %s")
            params.append(self.end)
        return " AND ".join(clauses) or "1=1", tuple(params)


def _milliseconds(value: str | None) -> datetime | None:
    if value is None:
        return None
    if len(value) > 15:
        raise ValueError("无效的时间范围")
    timestamp = EPOCH + timedelta(milliseconds=int(value))
    if timestamp.year < 1000:
        raise ValueError("无效的时间范围")
    return timestamp


def parse_window(params) -> Window:
    if params.get("day"):
        day = date.fromisoformat(params["day"])
        days = int(params.get("days", "1"))
        session = params.get("session", "all")
        if days not in (1, 7) or session not in (*SESSION_KEYS, "all") or day.year < 1001:
            raise ValueError("无效的比赛日或时段")
        end_day_start = datetime.combine(day, time(6)) - BEIJING
        return Window(end_day_start - DAY * (days - 1), end_day_start + DAY, days,
                      None if session == "all" else session)
    if params.get("hours"):
        hours = int(params["hours"])
        end = _milliseconds(params.get("at"))
        if hours not in (3, 6, 12) or end is None:
            raise ValueError("无效的最近时间范围")
        start = end - timedelta(hours=hours)
    else:
        start = _milliseconds(params.get("from"))
        end = _milliseconds(params.get("to"))
    if start is not None and end is not None and start > end:
        raise ValueError("结束时间须在开始时间之后或与其相同")
    return Window(start, end)


@dataclass(frozen=True)
class Scope:
    view: str
    window: Window
    player: str = ""
    opponent: str = ""

    @property
    def empty_pair(self) -> bool:
        return self.view == "matchup" and (
            not self.player or not self.opponent or self.player == self.opponent
        )

    def branches(self) -> list[tuple[str, tuple]]:
        if self.view in ("league", "upsets"):
            return [("1=1", ())]
        # The indexed equality narrows the scan; the binary check preserves exact player names.
        home = "home_player = %s AND CAST(home_player AS BINARY) = CAST(%s AS BINARY)"
        away = "away_player = %s AND CAST(away_player AS BINARY) = CAST(%s AS BINARY)"
        if self.view == "matchup":
            return [
                (f"{home} AND {away}", (a, a, b, b))
                for a, b in ((self.player, self.opponent), (self.opponent, self.player))
            ]
        return [
            (home, (self.player, self.player)),
            (f"{away} AND CAST(home_player AS BINARY) <> CAST(%s AS BINARY)", (self.player,) * 3),
        ]


def parse_scope(params) -> Scope:
    view = params.get("view", "league")
    player = params.get("player", "")
    opponent = params.get("opponent", "")
    if view not in ("league", "player", "matchup", "upsets") or (view == "player" and not player):
        raise ValueError("无效的分析类型或选手")
    if max(len(player), len(opponent)) > 128:
        raise ValueError("选手名称过长")
    return Scope(view, parse_window(params), player if view in ("player", "matchup") else "",
                 opponent if view == "matchup" else "")


def parse_cursor(cursor: str | None) -> tuple[datetime, str] | None:
    if cursor is None:
        return None
    stamp, separator, match_id = cursor.partition("|")
    if not separator or len(stamp) != 24 or not stamp.endswith("Z") or not 1 <= len(match_id) <= 32:
        raise ValueError("无效的赛果分页游标")
    played_at = datetime.fromisoformat(stamp[:-1])
    if played_at.year < 1000 or played_at.tzinfo is not None:
        raise ValueError("无效的赛果分页游标")
    return played_at, match_id


def match_page(conn, scope: Scope, before: tuple[datetime, str] | None = None) -> dict:
    if scope.view == "upsets":
        _, version = db.read_match_state(conn)
        return _upset_view(conn, version, scope.window, before, include_summary=False)
    if scope.empty_pair:
        return {"matches": [], "next_cursor": None}
    date_sql, date_args = scope.window.predicates(selected=True)
    cursor_sql, cursor_args = "", ()
    if before:
        stamp, match_id = before
        cursor_sql = " AND (played_at < %s OR (played_at = %s AND id < %s))"
        cursor_args = (stamp, stamp, match_id)
    if scope.view == "player":
        cursor_sql += " AND LENGTH(home_team) > 0 AND LENGTH(away_team) > 0 AND LENGTH(home_player) > 0 AND LENGTH(away_player) > 0"
    branches = []
    params = ()
    for side_sql, side_args in scope.branches():
        branches.append(
            f"SELECT {db.MATCH_COLUMNS} FROM basketball_matches WHERE ({date_sql}) AND ({side_sql})"
            f"{cursor_sql} ORDER BY played_at DESC, id DESC LIMIT %s"
        )
        params += date_args + side_args + cursor_args + (PAGE_SIZE + 1,)
    sql = branches[0]
    if len(branches) > 1:
        parts = [f"SELECT * FROM ({sql}) AS side_{index}" for index, sql in enumerate(branches)]
        union = " UNION ALL ".join(parts)
        sql = f"SELECT * FROM ({union}) AS page_rows ORDER BY played_at DESC, id DESC LIMIT %s"
        params += (PAGE_SIZE + 1,)
    with conn.cursor() as cursor:
        cursor.execute(sql, params)
        rows = cursor.fetchall()
    matches = [db.serialize_match(row) for row in rows[:PAGE_SIZE]]
    next_cursor = None
    if len(rows) > PAGE_SIZE:
        last = matches[-1]
        next_cursor = f"{last['date']}|{last['id']}"
    return {"matches": matches, "next_cursor": next_cursor}


def _new_score() -> dict:
    return dict(count=0, wins=0, losses=0, points=0, allowed=0, ties=0, closeGames=0, closeWins=0, closeLosses=0)


def _add_score(stats: dict, scored: int, allowed: int) -> None:
    margin = scored - allowed
    stats["count"] += 1
    stats["points"] += scored
    stats["allowed"] += allowed
    stats["wins" if margin > 0 else "losses" if margin < 0 else "ties"] += 1
    if abs(margin) <= 5:
        stats["closeGames"] += 1
        stats["closeWins"] += int(margin > 0)
        stats["closeLosses"] += int(margin < 0)


def _score_result(stats: dict) -> dict:
    return {**stats, "margin": (stats["points"] - stats["allowed"]) / stats["count"] if stats["count"] else None}


def _session(timestamp: datetime) -> str:
    hour = (timestamp.hour + 8 - 6) % 24
    return SESSION_KEYS[hour // 8]


def _valid_standing(match: dict) -> bool:
    return all(match[field] for field in ("home_player", "away_player", "home_team", "away_team"))


def _summarize(conn, scope: Scope) -> dict:
    player_rows, team_rows, rivals, combinations = {}, {}, {}, {}
    pair = _new_score()
    sessions = {key: _new_score() for key in SESSION_KEYS}
    count = 0
    if scope.view != "upsets" and not scope.empty_pair:
        dates, date_args = scope.window.predicates(selected=False)
        filters = [(f"({dates}) AND ({where})", date_args + params) for where, params in scope.branches()]
        records = db.stream_matches(conn, filters)
        for stamp, group in groupby(records, key=lambda row: row["played_at"]):
            # The original standings processed equal timestamps in descending match-ID order.
            slot = _session(stamp)
            in_selection = scope.window.session in (None, slot)
            for match in reversed(list(group)):
                if scope.view == "league":
                    sessions[slot]["count"] += 1
                    if in_selection:
                        count += 1
                        if _valid_standing(match):
                            standings.record_standing_match(player_rows, match)
                            standings.record_standing_match(team_rows, match, by_team=True)
                    continue
                home = match["home_player"] == scope.player
                side, other = ("home", "away") if home else ("away", "home")
                scored, allowed = match[f"{side}_score"], match[f"{other}_score"]
                _add_score(sessions[slot], scored, allowed)
                if not in_selection:
                    continue
                if scope.view == "player":
                    if _valid_standing(match):
                        count += 1
                        standings.record_standing_match(player_rows, match, player=scope.player)
                        standings.record_opponent(rivals, match[f"{other}_player"], scored > allowed)
                else:
                    count += 1
                    _add_score(pair, scored, allowed)
                    key = (match[f"{side}_team"], match[f"{other}_team"])
                    _add_score(combinations.setdefault(key, _new_score()), scored, allowed)
    return {
        "count": count,
        "players_standings": standings.finish_rows(player_rows),
        "teams_standings": standings.finish_team_rows(team_rows),
        "rivals": list(rivals.values()),
        "pair_stats": _score_result(pair) if pair["count"] else None,
        "combinations": [
            {"firstTeam": a, "secondTeam": b, **_score_result(stats)}
            for (a, b), stats in combinations.items()
        ],
        "sessions": [
            {"key": key, "count": stats["count"], "stats": _score_result(stats) if scope.view != "league" else None}
            for key, stats in sessions.items()
        ],
    }


_cache: OrderedDict = OrderedDict()
_cache_lock = Lock()


def _cached(key, build):
    now = monotonic()
    with _cache_lock:
        if key in _cache:
            expires, result = _cache[key]
            if now < expires:
                _cache.move_to_end(key)
                return result
    result = build()
    with _cache_lock:
        now = monotonic()
        expired = [cached_key for cached_key, (expires, _) in _cache.items() if now >= expires]
        for cached_key in expired:
            del _cache[cached_key]
        _cache[key] = (now + 60, result)
        _cache.move_to_end(key)
        if len(_cache) > 96:
            _cache.popitem(last=False)
    return result


def invalidate_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _metadata(conn) -> dict:
    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS total, MIN(played_at) AS earliest, MAX(played_at) AS latest FROM basketball_matches")
        row = cursor.fetchone()
    return {"total": row["total"], "earliest": db._iso(row["earliest"]), "latest": db._iso(row["latest"])}


def _players(conn) -> list[str]:
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT CAST(home_player AS BINARY) AS player FROM basketball_matches "
            "UNION SELECT DISTINCT CAST(away_player AS BINARY) AS player FROM basketball_matches"
        )
        return [row["player"].decode("utf-8") for row in cursor.fetchall() if row["player"]]


def _upset_view(conn, version, window: Window, before=None, *, include_summary: bool = True) -> dict:
    rounds = _cached((version, "upset_rounds"),
                     lambda: upsets.build_rounds(db.stream_matches(conn, [("1=1", ())])))
    timestamp = attrgetter("stamp")
    start = bisect_left(rounds, window.start, key=timestamp) if window.start is not None else 0
    end = len(rounds)
    if window.end is not None:
        upper_bound = bisect_left if window.league_days else bisect_right
        end = upper_bound(rounds, window.end, key=timestamp)
    if before is not None:
        end = bisect_left(rounds, before[0], hi=end, key=timestamp)

    indices = range(start, end)
    selected = (rounds[index] for index in (indices if include_summary else reversed(indices))
                if window.session is None or _session(rounds[index].stamp) == window.session)
    summary = {}
    if include_summary:
        all_selected = list(selected)
        history_end = bisect_right(rounds, all_selected[-1].stamp, hi=end, key=timestamp) if all_selected else 0
        summary["upset_summary"] = upsets.summarize(all_selected, islice(rounds, history_end), _session)
        summary["count"] = len(all_selected)
        page = all_selected[-(PAGE_SIZE + 1):][::-1]
    else:
        page = list(islice(selected, PAGE_SIZE + 1))

    visible = [round.serialize() for round in page[:PAGE_SIZE]]
    next_cursor = f"{visible[-1]['date']}|round" if len(page) > PAGE_SIZE else None
    return {"matches": [], "rounds": visible, "next_cursor": next_cursor, **summary}


def analysis_view(conn, scope: Scope) -> dict:
    sync_time, version = db.read_match_state(conn)
    page = (_upset_view(conn, version, scope.window) if scope.view == "upsets"
            else match_page(conn, scope))
    return {
        **_cached((version, "metadata"), lambda: _metadata(conn)),
        **_cached((version, scope), lambda: _summarize(conn, scope)),
        **page,
        "last_synced_at": sync_time,
        "players": _cached((version, "players"), lambda: _players(conn)) if scope.view == "matchup" else [],
    }
