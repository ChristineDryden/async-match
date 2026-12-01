import { describe, expect, it } from "vitest";
import { comparisonTimeFilter, filterByTime, readTimeFilter, timeQuery, withTimeQuery } from "./analysisTime";
import { LEAGUE_SESSIONS, leagueDaySpan } from "./leagueSessions";
import { formatMargin, scoreSummary, summarizeSessions, teamCombinations } from "./matchAnalysis";
import type { Match } from "../types/match";

function game(id: string, date: string, reverse = false): Match {
  return {
    id, date,
    home_player: reverse ? "Ray" : "Melo",
    away_player: reverse ? "Melo" : "Ray",
    home_team: reverse ? "Knicks" : "Lakers",
    away_team: reverse ? "Lakers" : "Knicks",
    home_score: 90,
    away_score: 85,
  };
}

const games = [
  game("too-early", "2026-12-26T21:59:59Z"),
  game("first-morning", "2026-12-26T22:00:00Z"),
  game("first-night", "2026-12-27T14:00:00Z"),
  game("new-year-night", "2026-12-31T21:59:59Z", true),
  game("afternoon", "2027-01-02T06:00:00Z"),
  game("last-night", "2027-01-02T21:59:59Z"),
  game("next-day", "2027-01-02T22:00:00Z"),
];

describe("analysis time links", () => {
  it("keeps only the same session for seven Beijing league days across New Year", () => {
    const query = { day: "2027-01-02", days: "7", session: "6" };
    const filter = readTimeFilter(query);
    expect(timeQuery(filter)).toEqual(query);
    expect(leagueDaySpan(query.day, 7).firstDay).toBe("2026-12-27");
    expect(filterByTime(games, filter).map(({ id }) => id)).toEqual([
      "first-night", "new-year-night", "last-night",
    ]);
    const comparison = filterByTime(games, comparisonTimeFilter(filter));
    expect(summarizeSessions(comparison, "Melo").map(({ count }) => count)).toEqual([1, 1, 3]);
  });

  it("keeps timestamps and other route fields while replacing outdated filter keys", () => {
    const rolling = { kind: "hours", hours: 3, at: 1798902000000 } as const;
    const query = withTimeQuery({ view: "matchup", player: "Melo", day: "2027-01-02", days: "7", session: "6" }, rolling);
    expect(query).toEqual({ view: "matchup", player: "Melo", hours: "3", at: "1798902000000" });
    expect(readTimeFilter(query)).toEqual(rolling);
    expect(readTimeFilter(timeQuery({ kind: "range", from: null, to: 0 }))).toEqual({ kind: "range", from: null, to: 0 });
    expect(readTimeFilter({ from: "20", to: "10" })).toEqual({ kind: "all" });
    expect(readTimeFilter({ day: "2027-02-30", session: "6" })).toEqual({ kind: "all" });
  });
});

describe("score summary", () => {
  it("keeps team assignment stable when home and away switch and counts a five-point margin", () => {
    const selected = filterByTime(games, { kind: "session", day: "2027-01-02", days: 7, session: LEAGUE_SESSIONS[2] });
    selected.push({ ...selected[0], id: "six-points", home_score: 91, home_team: "Celtics" });
    expect(scoreSummary(selected, "Melo")).toMatchObject({
      count: 4, wins: 3, losses: 1, closeGames: 3, closeWins: 2, closeLosses: 1, margin: 2.75,
    });
    expect(teamCombinations(selected, "Melo")).toMatchObject([
      { firstTeam: "Lakers", secondTeam: "Knicks", count: 3, wins: 2, losses: 1 },
      { firstTeam: "Celtics", secondTeam: "Knicks", count: 1, wins: 1, losses: 0 },
    ]);
    expect(formatMargin(-2.75)).toBe("-2.8");
    expect(formatMargin(2.75)).toBe("+2.8");
  });

  it("reports ties and uses an empty average when there are no games", () => {
    expect(scoreSummary([{ ...games[0], away_score: 90 }], "Melo")).toMatchObject({
      ties: 1, wins: 0, losses: 0, closeGames: 1, closeWins: 0, closeLosses: 0,
    });
    expect(scoreSummary([], "Melo").margin).toBeNull();
  });
});
