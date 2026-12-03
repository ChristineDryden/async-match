export interface Match {
  id: string;
  date: string;
  home_player: string;
  away_player: string;
  home_team: string;
  away_team: string;
  home_score: number;
  away_score: number;
  period_type?: string | null;
}

export interface MatchPage {
  matches: Match[];
  next_cursor: string | null;
  rounds?: UpsetRound[];
}

export type UpsetStatus = "upset" | "no_upset" | "unknown" | "incomplete";
export type UpsetRoundResult = Exclude<UpsetStatus, "upset"> | "one_upset" | "two_upsets" | "upset_pending";

export interface UpsetMatch extends Pick<Match, "id" | "home_player" | "away_player" | "home_score" | "away_score"> {
  prior_games: number;
  home_rate: number | null;
  away_rate: number | null;
  status: Exclude<UpsetStatus, "incomplete">;
}

export interface UpsetRound {
  date: string;
  status: UpsetStatus;
  result: UpsetRoundResult;
  matches: UpsetMatch[];
}

export interface UpsetFrequency {
  upsets: number;
  samples: number;
}

export interface UpsetSummary {
  round_counts: Partial<Record<UpsetStatus, number>>;
  round_result_counts: Partial<Record<UpsetRoundResult, number>>;
  forecast: {
    as_of: string;
    league_day: string;
    day_status: Exclude<UpsetStatus, "incomplete">;
    streak: number | null;
    baseline: UpsetFrequency;
    conditional: UpsetFrequency | null;
    day_counts: Partial<Record<UpsetStatus, number>>;
  } | null;
}

export interface ScoreSummary {
  count: number;
  wins: number;
  losses: number;
  points: number;
  allowed: number;
  ties: number;
  closeGames: number;
  closeWins: number;
  closeLosses: number;
  margin: number | null;
}

export interface SessionStats {
  key: string;
  count: number;
  stats: ScoreSummary | null;
}

export type AnalysisStanding = Omit<StandingRow, "pctDisplay" | "winRate" | "gbDisplay"> & { gb_display: string };

export interface AnalysisResponse extends MatchPage {
  count: number;
  total: number;
  earliest: string | null;
  latest: string | null;
  last_synced_at: string | null;
  players: string[];
  players_standings: AnalysisStanding[];
  teams_standings: AnalysisStanding[];
  rivals: Pick<OpponentRecord, "opponent" | "p" | "w" | "l">[];
  pair_stats: ScoreSummary | null;
  combinations: (ScoreSummary & { firstTeam: string; secondTeam: string })[];
  sessions: SessionStats[];
  upset_summary?: UpsetSummary;
}

export interface SyncResponse {
  watermark: string | null;
  scanned: number;
  inserted: number;
  skipped: number;
  latest: string | null;
  last_synced_at?: string | null;
  total: number;
}

export interface StandingRow {
  player: string;
  team: string;
  display: string;
  p: number;
  w: number;
  l: number;
  pct: number;
  pf: number;
  pa: number;
  l5: string;
  strk: string;
  rank: number;
  wl: string;
  pctDisplay: string;
  winRate: string;
  gbDisplay: string;
}

export interface PlayerGame {
  id: string;
  date: string;
  team: string;
  opponent: string;
  opponentTeam: string;
  playerScore: number;
  opponentScore: number;
  won: boolean;
  result: "W" | "L";
}

export interface OpponentRecord {
  opponent: string;
  p: number;
  w: number;
  l: number;
  wl: string;
  pct: number;
  pctDisplay: string;
  winRate: string;
}
