import http from "./http";
import type { AnalysisResponse, MatchPage, SyncResponse } from "../types/match";

export function fetchAnalysis(params: Record<string, string>, signal: AbortSignal) {
  return http.get<AnalysisResponse>("/api/analysis", { params, signal }).then((res) => res.data);
}

export function fetchMatchPage(params: Record<string, string>, cursor: string, signal: AbortSignal) {
  return http.get<MatchPage>("/api/matches/page", { params: { ...params, cursor }, signal })
    .then((res) => res.data);
}

export function syncMatches() {
  return http.post<SyncResponse>("/api/sync").then((res) => res.data);
}
