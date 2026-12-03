import { onScopeDispose, ref, shallowRef, watch, type ComputedRef } from "vue";
import { fetchAnalysis, fetchMatchPage } from "../api/matches";
import type { AnalysisResponse, Match, UpsetRound } from "../types/match";

export function useMatchAnalysis(query: ComputedRef<Record<string, string> | null>) {
  const data = shallowRef<AnalysisResponse | null>(null);
  const games = shallowRef<Match[]>([]);
  const rounds = shallowRef<UpsetRound[]>([]);
  const cursor = ref<string | null>(null);
  const loading = ref(false);
  const loadingMore = ref(false);
  const loadError = ref("");
  const pageError = ref("");
  let active: AbortController | null = null;

  async function reload() {
    active?.abort();
    const params = query.value;
    const request = new AbortController();
    active = request;
    games.value = [];
    rounds.value = [];
    cursor.value = null;
    loadError.value = "";
    pageError.value = "";
    loadingMore.value = false;
    loading.value = Boolean(params);
    if (!params) return;
    try {
      const result = await fetchAnalysis(params, request.signal);
      if (request.signal.aborted) return;
      data.value = result;
      games.value = result.matches;
      rounds.value = result.rounds ?? [];
      cursor.value = result.next_cursor;
    } catch (error) {
      if (!request.signal.aborted) loadError.value = String(error);
    } finally {
      if (!request.signal.aborted) loading.value = false;
    }
  }

  async function loadMore() {
    const request = active;
    const params = query.value;
    const next = cursor.value;
    if (!request || !params || !next || loadingMore.value) return;
    loadingMore.value = true;
    pageError.value = "";
    try {
      const result = await fetchMatchPage(params, next, request.signal);
      if (request.signal.aborted) return;
      games.value = [...games.value, ...result.matches];
      if (result.rounds) rounds.value = [...rounds.value, ...result.rounds];
      cursor.value = result.next_cursor;
    } catch {
      if (!request.signal.aborted) pageError.value = "无法加载更多赛果，请重试。";
    } finally {
      if (!request.signal.aborted) loadingMore.value = false;
    }
  }

  watch(() => JSON.stringify(query.value), reload, { immediate: true });
  onScopeDispose(() => active?.abort());
  return { data, games, rounds, cursor, loading, loadingMore, loadError, pageError, reload, loadMore };
}
