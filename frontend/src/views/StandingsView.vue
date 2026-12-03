<script setup lang="ts">
import { computed, ref, watch } from "vue";
import DataFreshness from "../components/DataFreshness.vue";
import SessionBreakdown from "../components/SessionBreakdown.vue";
import TimeFilterPanel from "../components/TimeFilterPanel.vue";
import LoadingRows from "../components/LoadingRows.vue";
import GameList from "../components/GameList.vue";
import StandingsTable from "../components/StandingsTable.vue";
import UpsetBreakdown from "../components/UpsetBreakdown.vue";
import { useRoute, useRouter } from "vue-router";
import { createUser, logout } from "../api/auth";
import { syncMatches } from "../api/matches";
import { markLoggedOut } from "../router";
import { formatDate, formatTime } from "../lib/format";
import { comparisonTimeFilter, readTimeFilter, timeFilterLabel, timeQuery } from "../lib/analysisTime";
import { LEAGUE_TIME_ZONE } from "../lib/leagueSessions";
import { formatMargin, formatRecord } from "../lib/matchAnalysis";
import { formatStanding } from "../lib/standings";
import { useMatchAnalysis } from "../lib/useMatchAnalysis";

type Mode = "team" | "player";

const route = useRoute();
const router = useRouter();
const mode = computed<Mode>(() => route.query.view === "team" ? "team" : "player");
const timeFilter = computed(() => readTimeFilter(route.query));
const filterQuery = computed(() => timeQuery(timeFilter.value));
const syncing = ref(false);
const syncStatus = ref("");
const showInvite = ref(false);
const inviteName = ref("");
const invitePassword = ref("");
const inviteStatus = ref("");
const inviting = ref(false);

const isMatchup = computed(() => route.query.view === "matchup");
const isUpsets = computed(() => route.query.view === "upsets");
const firstPlayer = computed(() => typeof route.query.player === "string" ? route.query.player : "");
const secondPlayer = computed(() => typeof route.query.opponent === "string" ? route.query.opponent : "");
const hasPair = computed(() =>
  Boolean(firstPlayer.value && secondPlayer.value && firstPlayer.value !== secondPlayer.value),
);
const pageTitle = computed(() => {
  if (isUpsets.value) return "爆冷统计 · Valhalla League";
  if (!isMatchup.value) return "Valhalla League 积分榜";
  if (!hasPair.value) return "选手交手 · Valhalla League";
  return `${firstPlayer.value} vs ${secondPlayer.value} · 选手交手`;
});
watch(pageTitle, (title) => {
  document.title = title;
}, { immediate: true });

const query = computed<Record<string, string>>(() => ({
  ...filterQuery.value,
  ...(isMatchup.value
    ? { view: "matchup", player: firstPlayer.value, opponent: secondPlayer.value }
    : { view: isUpsets.value ? "upsets" : "league" }),
}));
const { data, games, rounds, cursor, loading, loadingMore, loadError, pageError, reload, loadMore } = useMatchAnalysis(query);
const latest = computed(() => data.value?.latest ?? null);
const lastSyncedAt = computed(() => data.value?.last_synced_at ?? null);
const players = computed(() => (data.value?.players ?? []).slice().sort((a, b) => a.localeCompare(b, "zh-CN")));
const matchTimeZone = computed(() => timeFilter.value.kind === "session" ? LEAGUE_TIME_ZONE : undefined);
const count = computed(() => data.value?.count ?? 0);
const pairStats = computed(() => {
  const stats = data.value?.pair_stats;
  if (!stats) return null;
  const side = (name: string, wins: number, points: number, margin: number | null) => ({
    name,
    wins,
    winRate: ((wins / stats.count) * 100).toFixed(1) + "%",
    average: (points / stats.count).toFixed(1),
    margin: formatMargin(margin),
  });
  return {
    ...stats,
    sides: [
      side(firstPlayer.value, stats.wins, stats.points, stats.margin),
      side(secondPlayer.value, stats.losses, stats.allowed, stats.margin === null ? null : -stats.margin),
    ],
  };
});
const combinations = computed(() =>
  (data.value?.combinations ?? []).slice().sort((a, b) => b.count - a.count ||
    a.firstTeam.localeCompare(b.firstTeam) || a.secondTeam.localeCompare(b.secondTeam)),
);
const sessions = computed(() => data.value?.sessions ?? []);
const comparisonFilter = computed(() => comparisonTimeFilter(timeFilter.value));
const activeSession = computed(() => timeFilter.value.kind === "session" ? timeFilter.value.session?.key : undefined);
const rows = computed(() =>
  (mode.value === "team" ? data.value?.teams_standings : data.value?.players_standings)?.map(formatStanding) ?? [],
);
const windowLabel = computed(() => timeFilterLabel(timeFilter.value));
const headline = computed(() => `Valhalla League Basketball  ${formatDate(latest.value)}`);
const meta = computed(() =>
  `${data.value?.total ?? 0} 场已入库  ·  ${formatDate(data.value?.earliest)} – ${formatDate(latest.value)}  ·  MySQL`,
);

const countText = computed(() => {
  if (isUpsets.value) return `${windowLabel.value} · ${count.value} 个开赛时间`;
  if (isMatchup.value) {
    return hasPair.value ? `${windowLabel.value} · 交手 ${count.value} 场` : windowLabel.value;
  }
  return `${windowLabel.value} · ${count.value} 场 · 按${mode.value === "team" ? "球队" : "选手"}统计`;
});

function setMode(next: Mode | "matchup" | "upsets") {
  if (next === "matchup" && isMatchup.value) return;
  void router.push({ name: "standings", query: { ...filterQuery.value, view: next === "player" ? undefined : next } });
}

function setMatchupPlayer(side: "player" | "opponent", event: Event) {
  const value = (event.target as HTMLSelectElement).value;
  void router.replace({
    name: "standings",
    query: { ...route.query, [side]: value || undefined },
  });
}

async function onInvite() {
  inviteStatus.value = "";
  inviting.value = true;
  try {
    const data = await createUser(inviteName.value.trim(), invitePassword.value);
    inviteStatus.value = `已添加 ${data.user}`;
    inviteName.value = "";
    invitePassword.value = "";
  } catch (err: unknown) {
    const response = (err as { response?: { data?: { error?: string } } }).response;
    inviteStatus.value = response?.data?.error || "添加失败";
  } finally {
    inviting.value = false;
  }
}

async function onLogout() {
  try {
    await logout();
  } finally {
    markLoggedOut();
    await router.replace({ name: "login" });
  }
}

async function onSync() {
  syncing.value = true;
  syncStatus.value = "正在从 drafted.gg 增量同步…";
  try {
    const result = await syncMatches();
    await reload();
    const from = result.watermark ? "从 " + formatTime(result.watermark, LEAGUE_TIME_ZONE) + "（北京时间）" : "空库全量";
    syncStatus.value = `${from} · 新增 ${result.inserted} · 已存在跳过 ${result.skipped} · 库内 ${result.total} 场`;
  } catch (err) {
    const response = (err as { response?: { status?: number; data?: { error?: string } } }).response;
    syncStatus.value = response?.status === 409
      ? response.data?.error ?? "已有同步正在进行，请稍后查看。"
      : "同步失败：" + (response?.data?.error ?? String(err));
  } finally {
    syncing.value = false;
  }
}

</script>

<template>
  <div class="wrap">
    <div class="kicker">
      <div class="kicker-title">
        <span class="dot"></span>
        <span>{{ headline }}</span>
      </div>
      <div class="meta session-meta">
        <span>{{ loadError ? "Loading failed" : meta }}</span>
        <button type="button" class="text-btn" @click="showInvite = !showInvite">添加账号</button>
        <button type="button" class="text-btn" @click="onLogout">退出</button>
      </div>
    </div>

    <form v-if="showInvite" class="invite" @submit.prevent="onInvite">
      <label>
        新账号
        <input v-model="inviteName" name="invite-username" autocomplete="off" required />
      </label>
      <label>
        密码
        <input
          v-model="invitePassword"
          name="invite-password"
          type="password"
          autocomplete="new-password"
          minlength="6"
          required
        />
      </label>
      <button class="action" type="submit" :disabled="inviting">
        {{ inviting ? "正在添加" : "保存账号" }}
      </button>
      <span v-if="inviteStatus" class="meta">{{ inviteStatus }}</span>
    </form>

    <div class="toolbar">
      <div class="filters">
        <div class="tabs analysis-tabs" role="group" aria-label="分析视图">
          <button type="button" :class="{ active: !isMatchup && !isUpsets && mode === 'team' }" :aria-pressed="!isMatchup && !isUpsets && mode === 'team'" @click="setMode('team')">
            球队积分榜
          </button>
          <button type="button" :class="{ active: !isMatchup && !isUpsets && mode === 'player' }" :aria-pressed="!isMatchup && !isUpsets && mode === 'player'" @click="setMode('player')">
            选手积分榜
          </button>
          <button type="button" :class="{ active: isMatchup }" :aria-pressed="isMatchup" @click="setMode('matchup')">
            选手交手
          </button>
          <button type="button" :class="{ active: isUpsets }" :aria-pressed="isUpsets" @click="setMode('upsets')">
            爆冷统计
          </button>
        </div>
      </div>
      <button type="button" class="action primary" :disabled="syncing" @click="onSync">一键同步</button>
    </div>

    <TimeFilterPanel :latest="latest">
      <DataFreshness v-if="!loading && !loadError" :latest="latest" :last-synced-at="lastSyncedAt" />
      <p v-if="syncStatus" class="meta filter-status" role="status">{{ syncStatus }}</p>
    </TimeFilterPanel>

    <div v-if="isMatchup" class="matchup-controls">
      <label>
        选手 A
        <select class="analysis-input" :value="firstPlayer" @change="setMatchupPlayer('player', $event)">
          <option value="">选择选手</option>
          <option v-for="name in players.filter((name) => name !== secondPlayer)" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <label>
        选手 B
        <select class="analysis-input" :value="secondPlayer" @change="setMatchupPlayer('opponent', $event)">
          <option value="">选择选手</option>
          <option v-for="name in players.filter((name) => name !== firstPlayer)" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
    </div>

    <LoadingRows v-if="loading" />
    <p v-else-if="loadError" class="error">
      无法读取数据库比赛数据。请运行 python3 -m server.app 后刷新。<br />{{ loadError }}
    </p>
    <template v-else>
      <p class="meta selection-summary" role="status">{{ countText }}</p>

      <template v-if="isUpsets">
        <UpsetBreakdown v-if="data?.upset_summary" :summary="data.upset_summary" :rounds="rounds" />
      </template>
      <template v-else-if="isMatchup">
        <p v-if="!hasPair" class="empty">选择两位不同的选手查看交手记录。</p>
        <p v-else-if="!pairStats" class="empty">该时间范围内没有交手记录。</p>
        <template v-else>
          <div class="matchup-summary">
            <div v-for="side in pairStats.sides" :key="side.name" class="matchup-side">
              <strong>{{ side.name }}</strong>
              <dl>
                <div><dt>胜场</dt><dd>{{ side.wins }}</dd></div>
                <div><dt>胜率</dt><dd>{{ side.winRate }}</dd></div>
                <div><dt>场均得分</dt><dd>{{ side.average }}</dd></div>
                <div><dt>场均分差</dt><dd>{{ side.margin }}</dd></div>
              </dl>
            </div>
          </div>
          <p v-if="pairStats.ties" class="meta">平局 {{ pairStats.ties }} 场</p>
          <p class="meta close-games">
            5 分以内（含 5 分） · {{ pairStats.closeGames }} 场
            <template v-if="pairStats.closeGames">
              · {{ firstPlayer }} {{ formatRecord(pairStats.closeWins, pairStats.closeLosses, pairStats.closeGames - pairStats.closeWins - pairStats.closeLosses) }}
            </template>
          </p>
          <section class="section">
            <h2>按使用球队看交手</h2>
            <div class="board-scroll">
              <table class="board">
                <thead>
                  <tr>
                    <th scope="col">{{ firstPlayer }} 使用球队</th>
                    <th scope="col">{{ secondPlayer }} 使用球队</th>
                    <th scope="col">场次</th>
                    <th scope="col">{{ firstPlayer }} 战绩</th>
                    <th scope="col">{{ firstPlayer }} 场均分差</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="group in combinations" :key="JSON.stringify([group.firstTeam, group.secondTeam])">
                    <td>{{ group.firstTeam }}</td>
                    <td>{{ group.secondTeam }}</td>
                    <td>{{ group.count }}</td>
                    <td>{{ formatRecord(group.wins, group.losses, group.ties) }}</td>
                    <td>{{ formatMargin(group.margin) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </template>
      </template>
      <div v-else-if="rows.length" class="board-scroll">
        <StandingsTable :rows="rows" :filter-query="filterQuery" :board-mode="mode" />
      </div>
      <p v-else class="empty">该时间窗口内没有篮球比赛，换一个时间范围或点同步。</p>

      <SessionBreakdown
        v-if="!isUpsets && (isMatchup ? hasPair && sessions.some(({ count }) => count > 0) : timeFilter.kind === 'session')"
        :sessions="sessions"
        :player="isMatchup ? firstPlayer : undefined"
        :window-label="timeFilterLabel(comparisonFilter)"
        :active-session="activeSession"
      />

      <section v-if="games.length" class="results">
        <h2>{{ isMatchup ? "交手明细" : "篮球赛果" }}</h2>
        <GameList :matches="games" :time-zone="matchTimeZone" />
      </section>
      <div v-if="(games.length || rounds.length) && (cursor || (isUpsets ? rounds.length : games.length) < count)" class="result-actions">
        <span class="meta">已显示 {{ isUpsets ? rounds.length : games.length }} / {{ count }} {{ isUpsets ? "组" : "场" }}</span>
        <button v-if="cursor" type="button" class="action" :disabled="loadingMore" @click="loadMore">
          {{ loadingMore ? "加载中…" : isUpsets ? "查看更多分组" : "查看更多赛果" }}
        </button>
        <span v-if="pageError" class="error" role="alert">{{ pageError }}</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.analysis-tabs {
  flex-wrap: wrap;
}

.matchup-controls,
.result-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0;
}

.analysis-input {
  min-height: 36px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--cell);
  color: var(--text);
  color-scheme: dark;
  font: inherit;
}

.analysis-input:focus-visible {
  outline: 2px solid var(--green);
  outline-offset: 2px;
}

.filter-status {
  margin: 0;
}

.matchup-controls {
  gap: 16px;
  margin-top: 18px;
}

.matchup-controls label {
  display: grid;
  gap: 4px;
  width: min(240px, 100%);
  color: var(--muted);
}

.selection-summary {
  margin: 16px 0 10px;
}

.matchup-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr));
  gap: 8px;
}

.matchup-side {
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--panel);
}

.matchup-side strong {
  font-size: 16px;
}

.matchup-side dl {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
  margin: 12px 0 0;
}

.matchup-side dt {
  color: var(--muted);
  font-size: 12px;
}

.matchup-side dd {
  margin: 0;
  font-size: 16px;
  font-variant-numeric: tabular-nums;
}

.result-actions {
  justify-content: center;
  margin-top: 14px;
}

@media (max-width: 800px) {
  .analysis-input {
    min-height: 44px;
  }

  .matchup-side dl {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
