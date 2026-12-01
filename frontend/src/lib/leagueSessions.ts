import type { Match } from "../types/match";

export const LEAGUE_TIME_ZONE = "Asia/Shanghai";
const DAY_MS = 24 * 60 * 60 * 1000;

const leagueDayFormat = new Intl.DateTimeFormat("en-CA", {
  timeZone: LEAGUE_TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

export const LEAGUE_SESSIONS = [
  { key: "4", label: "06:00–14:00", start: "06", end: "14", overnight: false },
  { key: "5", label: "14:00–22:00", start: "14", end: "22", overnight: false },
  { key: "6", label: "22:00–次日 06:00", start: "22", end: "06", overnight: true },
] as const;

export type LeagueSession = (typeof LEAGUE_SESSIONS)[number];

export function leagueDay(timestamp: number): string {
  const parts = leagueDayFormat.formatToParts(timestamp - 6 * 60 * 60 * 1000);
  return ["year", "month", "day"]
    .map((type) => parts.find((part) => part.type === type)?.value)
    .join("-");
}

export function leagueSessionBounds(day: string, session: LeagueSession) {
  const from = Date.parse(`${day}T${session.start}:00:00+08:00`);
  const to = Date.parse(`${day}T${session.end}:00:00+08:00`);
  return { from, to: session.overnight ? to + DAY_MS : to };
}

export function isLeagueDay(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const timestamp = Date.parse(`${value}T00:00:00Z`);
  return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 10) === value;
}

export function leagueDaySpan(day: string, days: number) {
  const lastStart = leagueSessionBounds(day, LEAGUE_SESSIONS[0]).from;
  const lookback = (days - 1) * DAY_MS;
  const from = lastStart - lookback;
  const firstDay = new Date(Date.parse(`${day}T00:00:00Z`) - lookback).toISOString().split("T")[0];
  return { from, to: lastStart + DAY_MS, firstDay };
}

export function filterMatchesByLeagueDays(
  matches: Match[], day: string, days: number, session?: LeagueSession,
) {
  const { from, to } = leagueDaySpan(day, days);
  const dayStart = to - DAY_MS;
  const bounds = session ? leagueSessionBounds(day, session) : { from: dayStart, to };
  const startOffset = bounds.from - dayStart;
  const endOffset = bounds.to - dayStart;
  return matches.filter((match) => {
    const elapsed = Date.parse(match.date) - from;
    const offset = elapsed % DAY_MS;
    return elapsed >= 0 && elapsed < to - from && offset >= startOffset && offset < endOffset;
  });
}

export function filterMatchesBySession(matches: Match[], day: string, session: LeagueSession) {
  return filterMatchesByLeagueDays(matches, day, 1, session);
}

export function leagueSessionKey(date: string): LeagueSession["key"] | undefined {
  const timestamp = Date.parse(date);
  if (!Number.isFinite(timestamp)) return;
  const hour = new Date(timestamp + 8 * 60 * 60 * 1000).getUTCHours();
  if (hour >= 6 && hour < 14) return "4";
  if (hour >= 14 && hour < 22) return "5";
  return "6";
}
