from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import groupby
from typing import Callable, Iterable

from server import db

UPSET = "upset"
NO_UPSET = "no_upset"
UNKNOWN = "unknown"
INCOMPLETE = "incomplete"
KNOWN = (UPSET, NO_UPSET)


@dataclass(frozen=True)
class Round:
    stamp: datetime
    status: str
    matches: list[dict]

    @property
    def result(self) -> str:
        if self.status != UPSET:
            return self.status
        if any(match["status"] == UNKNOWN for match in self.matches):
            return "upset_pending"
        count = sum(match["status"] == UPSET for match in self.matches)
        return "two_upsets" if count == 2 else "one_upset"

    def serialize(self) -> dict:
        return {"date": db._iso(self.stamp), "status": self.status, "result": self.result, "matches": self.matches}


@dataclass
class Record:
    first_wins: int = 0
    second_wins: int = 0
    games: int = 0


def _round_status(matches: list[dict]) -> str:
    if len(matches) not in (1, 2):
        return INCOMPLETE
    statuses = {match["status"] for match in matches}
    if UPSET in statuses:
        return UPSET
    return UNKNOWN if UNKNOWN in statuses else NO_UPSET


def build_rounds(records: Iterable[dict]) -> list[Round]:
    history: dict[tuple[str, str], Record] = {}
    rounds = []
    for stamp, group in groupby(records, key=lambda row: row["played_at"]):
        matches = []
        results = []
        for match in group:
            home, away = match["home_player"], match["away_player"]
            margin = match["home_score"] - match["away_score"]
            status = UNKNOWN
            home_rate = away_rate = None
            games = 0
            if home and away and home != away:
                first, second = sorted((home, away))
                record = history.setdefault((first, second), Record())
                home_wins, away_wins = record.first_wins, record.second_wins
                if home != first:
                    home_wins, away_wins = away_wins, home_wins
                games = record.games
                if games:
                    home_rate, away_rate = home_wins / games, away_wins / games
                    status = UPSET if (home_wins - away_wins) * margin < 0 else NO_UPSET
                elif margin == 0:
                    status = NO_UPSET
                results.append((record, margin if home == first else -margin))
            matches.append({
                "id": match["id"],
                "home_player": home,
                "away_player": away,
                "home_score": match["home_score"],
                "away_score": match["away_score"],
                "prior_games": games,
                "home_rate": home_rate,
                "away_rate": away_rate,
                "status": status,
            })
        rounds.append(Round(stamp, _round_status(matches), matches))
        # Every game in the group uses the same pre-game history.
        for record, first_margin in results:
            record.games += 1
            record.first_wins += int(first_margin > 0)
            record.second_wins += int(first_margin < 0)
    return rounds


def league_day(stamp: datetime):
    # UTC+8, with the league day starting at 06:00 Beijing time.
    return (stamp + timedelta(hours=2)).date()


def _frequency(counts: Counter) -> dict:
    return {"upsets": counts[UPSET], "samples": counts[UPSET] + counts[NO_UPSET]}


def summarize(rounds: list[Round], historical: Iterable[Round], session: Callable[[datetime], str]) -> dict:
    summary = {
        "round_counts": dict(Counter(round.status for round in rounds)),
        "round_result_counts": dict(Counter(round.result for round in rounds)),
    }
    if not rounds:
        return {**summary, "forecast": None}

    baseline = Counter()
    by_context = defaultdict(Counter)
    days = Counter()
    anchor = rounds[-1]
    anchor_day = league_day(anchor.stamp)
    streak = None
    day_status = NO_UPSET
    for day, group in groupby(historical, key=lambda round: league_day(round.stamp)):
        streak = None
        day_status = NO_UPSET
        previous = False
        sessions = set()
        for round in group:
            status = round.status
            sessions.add(session(round.stamp))
            if previous and status in KNOWN:
                baseline[status] += 1
                if streak is not None:
                    by_context[(day_status, streak)][status] += 1
            if status == UPSET:
                day_status = UPSET
            elif status not in KNOWN and day_status != UPSET:
                day_status = UNKNOWN
            if status == NO_UPSET:
                streak = (streak or 0) + 1
            else:
                streak = 0 if status == UPSET else None
            previous = True
        if day < anchor_day and len(sessions) == 3:
            days[day_status] += 1

    return {
        **summary,
        "forecast": {
            "as_of": db._iso(anchor.stamp),
            "league_day": anchor_day.isoformat(),
            "day_status": day_status,
            "streak": streak,
            "baseline": _frequency(baseline),
            "conditional": _frequency(by_context[(day_status, streak)]) if streak is not None else None,
            "day_counts": dict(days),
        },
    }
