<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import DataFreshness from "../components/DataFreshness.vue";
import LoadingRows from "../components/LoadingRows.vue";
import SessionBreakdown from "../components/SessionBreakdown.vue";
import TimeFilterPanel from "../components/TimeFilterPanel.vue";
import { fetchMatches } from "../api/matches";
import { formatTime } from "../lib/format";
import { comparisonTimeFilter, filterByTime, readTimeFilter, timeFilterLabel, timeQuery } from "../lib/analysisTime";
import { LEAGUE_TIME_ZONE } from "../lib/leagueSessions";
import {
  computePlayerStandings,
  opponentRecords,
  playerMatchLog,
} from "../lib/standings";
import type { Match, OpponentRecord, PlayerGame } from "../types/match";

const route = useRoute();
const player = computed(() => String(route.query.name || ""));
const matches = ref<Match[]>([]);
const latest = ref<string | null>(null);
const lastSyncedAt = ref<string | null>(null);
const loadError = ref("");
const loaded = ref(false);
const timeFilter = computed(() => readTimeFilter(route.query));
const filterQuery = computed(() => timeQuery(timeFilter.value));
const playerQuery = computed(() => ({ ...filterQuery.value, board: route.query.board === "team" ? "team" : undefined }));
const timeZone = computed(() => timeFilter.value.kind === "session" ? LEAGUE_TIME_ZONE : undefined);
const filtered = computed(() => filterByTime(matches.value, timeFilter.value));
const comparisonFilter = computed(() => comparisonTimeFilter(timeFilter.value));
const comparisonMatches = computed(() => filterByTime(matches.value, comparisonFilter.value)
  .filter((match) => match.home_player === player.value || match.away_player === player.value));
const activeSession = computed(() => timeFilter.value.kind === "session" ? timeFilter.value.session?.key : undefined);

const log = computed<PlayerGame[]>(() =>
  player.value ? playerMatchLog(filtered.value, player.value) : [],
);
const rivals = computed<OpponentRecord[]>(() => opponentRecords(log.value));
const self = computed(() =>
  computePlayerStandings(filtered.value).find((row) => row.player === player.value),
);
const summary = computed(() => {
  if (self.value) {
    return `${self.value.display} · ${self.value.p} 场 · ${self.value.wl} · ${self.value.pctDisplay}`;
  }
  return `${log.value.length} 场对战记录`;
});

watch(
  player,
  (name) => {
    document.title = name ? `${name} · 对战记录` : "选手对战记录";
  },
  { immediate: true },
);

onMounted(async () => {
  try {
    const data = await fetchMatches();
    matches.value = data.matches || [];
    latest.value = data.latest || matches.value[0]?.date || null;
    lastSyncedAt.value = data.last_synced_at ?? null;
  } catch (err) {
    loadError.value = String(err);
  } finally {
    loaded.value = true;
  }
});
</script>

<template>
  <div class="wrap">
    <router-link class="back" :to="{ name: 'standings', query: { ...filterQuery, view: playerQuery.board } }">← 返回积分榜</router-link>
    <div class="kicker">
      <h1>{{ player || "未指定选手" }}</h1>
      <div class="sub">{{ player ? summary : "" }}</div>
    </div>

    <TimeFilterPanel v-if="player" :latest="latest">
      <DataFreshness v-if="loaded && !loadError" :latest="latest" :last-synced-at="lastSyncedAt" />
    </TimeFilterPanel>

    <LoadingRows v-if="player && !loaded" />
    <p v-else-if="!player" class="error">缺少选手名称。</p>
    <p v-else-if="loadError" class="error">无法读取比赛数据。</p>
    <template v-else>
      <p class="meta" role="status">{{ timeFilterLabel(timeFilter) }} · {{ log.length }} 场</p>
      <SessionBreakdown
        v-if="comparisonMatches.length"
        :matches="comparisonMatches"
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
      </section>
    </template>
  </div>
</template>
