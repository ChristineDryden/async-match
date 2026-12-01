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
