import type { LocationQuery } from "vue-router";
import type { Match } from "../types/match";
import { formatTime } from "./format";
import {
  filterMatchesByLeagueDays,
  isLeagueDay,
  leagueDay,
  leagueDaySpan,
  leagueSessionBounds,
  LEAGUE_SESSIONS,
  LEAGUE_TIME_ZONE,
  type LeagueSession,
} from "./leagueSessions";
import { filterMatchesByHours, filterMatchesByRange } from "./standings";

export const ROLLING_WINDOWS = [{ key: "1", hours: 3 }, { key: "2", hours: 6 }, { key: "3", hours: 12 }] as const;

export type TimeFilter =
  | { kind: "all" }
  | { kind: "hours"; hours: number; at: number }
  | { kind: "session"; day: string; days: 1 | 7; session?: LeagueSession }
  | { kind: "range"; from: number | null; to: number | null };

const FILTER_KEYS = ["hours", "at", "day", "days", "session", "from", "to"] as const;

function timestamp(value: LocationQuery[string]): number | null {
  if (typeof value !== "string" || !/^-?\d+$/.test(value)) return null;
  const ms = Number(value);
  return Number.isFinite(new Date(ms).getTime()) ? ms : null;
}

export function readTimeFilter(query: LocationQuery): TimeFilter {
  const day = query.day;
  const session = LEAGUE_SESSIONS.find(({ key }) => key === query.session);
  if (typeof day === "string" && isLeagueDay(day) && (session || query.session === "all")) {
    return { kind: "session", day, days: query.days === "7" ? 7 : 1, session };
  }
  const window = ROLLING_WINDOWS.find(({ hours }) => String(hours) === query.hours);
  const at = timestamp(query.at);
  if (window && at !== null) return { kind: "hours", hours: window.hours, at };
  const from = timestamp(query.from);
  const to = timestamp(query.to);
  if ((from !== null || to !== null) && (from === null || to === null || from <= to)) {
    return { kind: "range", from, to };
  }
  return { kind: "all" };
}

export function timeQuery(filter: TimeFilter): Record<string, string> {
  switch (filter.kind) {
    case "session":
      return { day: filter.day, days: String(filter.days), session: filter.session?.key ?? "all" };
    case "hours":
      return { hours: String(filter.hours), at: String(filter.at) };
    case "range":
      return {
        ...(filter.from !== null ? { from: String(filter.from) } : {}),
        ...(filter.to !== null ? { to: String(filter.to) } : {}),
      };
    default:
      return {};
  }
}

export function withTimeQuery(query: LocationQuery, filter: TimeFilter) {
  const rest = { ...query };
  for (const key of FILTER_KEYS) delete rest[key];
  return { ...rest, ...timeQuery(filter) };
}

export function defaultLeagueDay(latest: string | null): string {
  const timestamp = Date.parse(latest ?? "");
  return leagueDay(Number.isFinite(timestamp) ? timestamp : Date.now());
}

export function filterByTime(matches: Match[], filter: TimeFilter): Match[] {
  switch (filter.kind) {
    case "hours":
      return filterMatchesByHours(matches, filter.hours, filter.at);
    case "session":
      return filterMatchesByLeagueDays(matches, filter.day, filter.days, filter.session);
    case "range":
      return filterMatchesByRange(matches, filter.from, filter.to);
    default:
      return matches;
  }
}

export function comparisonTimeFilter(filter: TimeFilter): TimeFilter {
  return filter.kind === "session" ? { ...filter, session: undefined } : filter;
}

export function timeFilterLabel(filter: TimeFilter): string {
  const format = (timestamp: number, timeZone?: string) =>
    formatTime(new Date(timestamp).toISOString(), timeZone, true);
  if (filter.kind === "hours") {
    return `近 ${filter.hours} 小时（截至 ${format(filter.at, LEAGUE_TIME_ZONE)} 北京时间）`;
  }
  if (filter.kind === "session") {
    if (filter.days === 1 && filter.session) {
      const { from, to } = leagueSessionBounds(filter.day, filter.session);
      return `${format(from, LEAGUE_TIME_ZONE)} – ${format(to, LEAGUE_TIME_ZONE)}（北京时间）`;
    }
    const { firstDay } = leagueDaySpan(filter.day, filter.days);
    const dates = filter.days === 1 ? filter.day : `${firstDay} 至 ${filter.day}`;
    return `${dates} · 每日 ${filter.session?.label ?? "全部时段"}（北京时间）`;
  }
  if (filter.kind === "range") {
    const start = filter.from === null ? "" : format(filter.from);
    const end = filter.to === null ? "" : format(filter.to);
    if (!start) return `截至 ${end}`;
    if (!end) return `从 ${start} 起`;
    return `${start} – ${end}`;
  }
  return "全部数据";
}
