<script setup lang="ts">
import { computed, watch } from "vue";
import { useRoute } from "vue-router";
import DataFreshness from "../components/DataFreshness.vue";
import LoadingRows from "../components/LoadingRows.vue";
import SessionBreakdown from "../components/SessionBreakdown.vue";
import TimeFilterPanel from "../components/TimeFilterPanel.vue";
import { formatTime } from "../lib/format";
import { comparisonTimeFilter, readTimeFilter, timeFilterLabel, timeQuery } from "../lib/analysisTime";
import { LEAGUE_TIME_ZONE } from "../lib/leagueSessions";
import { formatOpponents, formatStanding, playerMatchLog } from "../lib/standings";
import { useMatchAnalysis } from "../lib/useMatchAnalysis";

const route = useRoute();
const player = computed(() => String(route.query.name || ""));
const timeFilter = computed(() => readTimeFilter(route.query));
const filterQuery = computed(() => timeQuery(timeFilter.value));
const playerQuery = computed(() => ({ ...filterQuery.value, board: route.query.board === "team" ? "team" : undefined }));
const timeZone = computed(() => timeFilter.value.kind === "session" ? LEAGUE_TIME_ZONE : undefined);
const query = computed<Record<string, string> | null>(() =>
  player.value ? { ...filterQuery.value, view: "player", player: player.value } : null,
);
const { data, games, cursor, loading, loadingMore, loadError, pageError, loadMore } = useMatchAnalysis(query);
const latest = computed(() => data.value?.latest ?? null);
const lastSyncedAt = computed(() => data.value?.last_synced_at ?? null);
const count = computed(() => data.value?.count ?? 0);
const comparisonFilter = computed(() => comparisonTimeFilter(timeFilter.value));
const sessions = computed(() => data.value?.sessions ?? []);
const activeSession = computed(() => timeFilter.value.kind === "session" ? timeFilter.value.session?.key : undefined);
const log = computed(() => playerMatchLog(games.value, player.value));
const rivals = computed(() => formatOpponents(data.value?.rivals ?? []));
const summary = computed(() => {
  if (!data.value || loading.value || loadError.value) return "";
  const standing = data.value.players_standings[0];
  if (standing) {
    const self = formatStanding(standing);
    return `${self.display} · ${self.p} 场 · ${self.wl} · ${self.pctDisplay}`;
  }
  return `${count.value} 场对战记录`;
});

watch(
  player,
  (name) => {
    document.title = name ? `${name} · 对战记录` : "选手对战记录";
  },
  { immediate: true },
);

</script>

<template>
  <div class="wrap">
    <router-link class="back" :to="{ name: 'standings', query: { ...filterQuery, view: playerQuery.board } }">← 返回积分榜</router-link>
    <div class="kicker">
      <h1>{{ player || "未指定选手" }}</h1>
      <div class="sub">{{ player ? summary : "" }}</div>
    </div>

    <TimeFilterPanel v-if="player" :latest="latest">
      <DataFreshness v-if="data && !loadError" :latest="latest" :last-synced-at="lastSyncedAt" />
    </TimeFilterPanel>

    <LoadingRows v-if="loading" />
    <p v-else-if="!player" class="error">缺少选手名称。</p>
    <p v-else-if="loadError" class="error">无法读取比赛数据。</p>
    <template v-else>
      <p class="meta" role="status">{{ timeFilterLabel(timeFilter) }} · {{ count }} 场</p>
      <SessionBreakdown
        v-if="sessions.some(({ count }) => count > 0)"
        :sessions="sessions"
        :player="player"
        :window-label="timeFilterLabel(comparisonFilter)"
        :active-session="activeSession"
      />
      <section class="section">
        <h2>对战过的选手</h2>
        <p v-if="!rivals.length" class="empty">该时间范围内没有对战记录。</p>
        <div v-else class="board-scroll">
          <table class="board">
            <thead>
              <tr>
                <th>#</th>
                <th class="name-h">对手</th>
                <th>P</th>
                <th>W-L</th>
                <th>PCT</th>
                <th>胜率</th>
                <th>交手明细</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in rivals" :key="row.opponent">
                <td class="rank">{{ i + 1 }}</td>
                <td class="name">
                  <router-link :to="{ name: 'player', query: { ...playerQuery, name: row.opponent } }">
                    {{ row.opponent }}
                  </router-link>
                </td>
                <td class="stat">{{ row.p }}</td>
                <td class="stat">{{ row.wl }}</td>
                <td class="stat">{{ row.pctDisplay }}</td>
                <td class="stat">{{ row.winRate }}</td>
                <td>
                  <router-link
                    :to="{ name: 'standings', query: { ...filterQuery, view: 'matchup', player, opponent: row.opponent } }"
                    :aria-label="`查看 ${player} 与 ${row.opponent} 的交手`"
                  >查看交手</router-link>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="section">
        <h2>比赛明细</h2>
        <p v-if="!log.length" class="empty">没有找到该选手的比赛。</p>
        <article v-for="game in log" :key="game.id" class="game player-game">
          <div class="side" :class="game.won ? 'winner' : 'loser'">
            <div class="pname">{{ player }}</div>
            <div class="tname">{{ game.team }}</div>
          </div>
          <div>
            <div class="score">{{ game.playerScore }} – {{ game.opponentScore }}</div>
            <div class="mid">{{ formatTime(game.date, timeZone) }} · #{{ game.id }}</div>
          </div>
          <div class="side away" :class="game.won ? 'loser' : 'winner'">
            <div class="pname">
              <router-link :to="{ name: 'player', query: { ...playerQuery, name: game.opponent } }">
                {{ game.opponent }}
              </router-link>
            </div>
            <div class="tname">{{ game.opponentTeam }}</div>
          </div>
          <div class="badge" :class="game.result">{{ game.result }}</div>
        </article>
        <div v-if="cursor || games.length < count" class="result-actions">
          <span class="meta">已显示 {{ games.length }} / {{ count }} 场</span>
          <button v-if="cursor" type="button" class="action" :disabled="loadingMore" @click="loadMore">
            {{ loadingMore ? "加载中…" : "查看更多赛果" }}
          </button>
          <span v-if="pageError" class="error" role="alert">{{ pageError }}</span>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.result-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 14px;
}
</style>
