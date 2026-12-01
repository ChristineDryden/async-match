import { describe, expect, it } from "vitest";
import { filterMatchesBySession, leagueDay, LEAGUE_SESSIONS } from "./leagueSessions";
import type { Match } from "../types/match";

const [morning, afternoon, overnight] = LEAGUE_SESSIONS;

const match = (id: string, date: string): Match => ({
  id,
  date,
  home_player: "Melo",
  away_player: "Ray",
  home_team: "Los Angeles Lakers",
  away_team: "New York Knicks",
  home_score: 90,
  away_score: 70,
});

describe("Valhalla League sessions", () => {
  it("includes each starting boundary and excludes the ending boundary across a year change", () => {
    const day = "2026-12-31";
    const games = [
      match("before", "2026-12-30T21:59:59.999Z"),
      match("06:00", "2026-12-30T22:00:00.000Z"),
      match("14:00", "2026-12-31T06:00:00.000Z"),
      match("22:00", "2026-12-31T14:00:00.000Z"),
      match("00:00", "2026-12-31T16:00:00.000Z"),
      match("05:59", "2026-12-31T21:59:59.999Z"),
      match("next", "2026-12-31T22:00:00.000Z"),
      match("invalid", "invalid"),
    ];
    expect(filterMatchesBySession(games, day, morning).map(({ id }) => id)).toEqual(["06:00"]);
    expect(filterMatchesBySession(games, day, afternoon).map(({ id }) => id)).toEqual(["14:00"]);
    expect(filterMatchesBySession(games, day, overnight).map(({ id }) => id)).toEqual(["22:00", "00:00", "05:59"]);
  });

  it("uses the previous league day before 06:00 in Beijing", () => {
    expect(leagueDay(Date.parse("2026-12-31T21:59:59.999Z"))).toBe("2026-12-31");
    expect(leagueDay(Date.parse("2026-12-31T22:00:00.000Z"))).toBe("2027-01-01");
  });
});
