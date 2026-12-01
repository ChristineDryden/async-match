import type { Match } from "../types/match";
import { leagueSessionKey, LEAGUE_SESSIONS } from "./leagueSessions";

export function scoreSummary(matches: Match[], player: string) {
  let wins = 0;
  let losses = 0;
  let points = 0;
  let allowed = 0;
  let closeWins = 0;
  let closeLosses = 0;
  let closeGames = 0;
  for (const match of matches) {
    const isHome = match.home_player === player;
    const scored = isHome ? match.home_score : match.away_score;
    const conceded = isHome ? match.away_score : match.home_score;
    const margin = scored - conceded;
    points += scored;
    allowed += conceded;
    if (margin > 0) wins++;
    if (margin < 0) losses++;
    if (Math.abs(margin) <= 5) {
      closeGames++;
      if (margin > 0) closeWins++;
      if (margin < 0) closeLosses++;
    }
  }
  const count = matches.length;
  return {
    count, wins, losses, points, allowed, closeGames, closeWins, closeLosses,
    ties: count - wins - losses,
    margin: count ? (points - allowed) / count : null,
  };
}

export function formatRecord(wins: number, losses: number, ties: number): string {
  return ties ? `${wins} 胜 ${losses} 负 ${ties} 平` : `${wins} 胜 ${losses} 负`;
}

export function formatMargin(margin: number | null): string {
  if (margin === null) return "—";
  const rounded = Number(margin.toFixed(1));
  return `${rounded > 0 ? "+" : ""}${rounded.toFixed(1)}`;
}

export function teamCombinations(matches: Match[], firstPlayer: string) {
  const groups = new Map<string, { firstTeam: string; secondTeam: string; matches: Match[] }>();
  for (const match of matches) {
    const firstIsHome = match.home_player === firstPlayer;
    const firstTeam = firstIsHome ? match.home_team : match.away_team;
    const secondTeam = firstIsHome ? match.away_team : match.home_team;
    const key = JSON.stringify([firstTeam, secondTeam]);
    const group = groups.get(key);
    if (group) group.matches.push(match);
    else groups.set(key, { firstTeam, secondTeam, matches: [match] });
  }
  return [...groups.entries()]
    .map(([key, { firstTeam, secondTeam, matches }]) => ({
      key, firstTeam, secondTeam, ...scoreSummary(matches, firstPlayer),
    }))
    .sort((a, b) => b.count - a.count || a.firstTeam.localeCompare(b.firstTeam) ||
      a.secondTeam.localeCompare(b.secondTeam));
}

export function summarizeSessions(matches: Match[], player?: string) {
  const groups: Record<string, Match[]> = { "4": [], "5": [], "6": [] };
  for (const match of matches) {
    const key = leagueSessionKey(match.date);
    if (key) groups[key].push(match);
  }
  return LEAGUE_SESSIONS.map((session) => ({
    ...session,
    count: groups[session.key].length,
    stats: player ? scoreSummary(groups[session.key], player) : null,
  }));
}
