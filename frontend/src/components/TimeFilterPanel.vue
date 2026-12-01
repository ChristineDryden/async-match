<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import DateTimePicker from "./DateTimePicker.vue";
import { defaultLeagueDay, readTimeFilter, ROLLING_WINDOWS, withTimeQuery, type TimeFilter } from "../lib/analysisTime";
import { isLeagueDay, LEAGUE_SESSIONS, type LeagueSession } from "../lib/leagueSessions";

const props = defineProps<{ latest: string | null }>();
const route = useRoute();
const router = useRouter();
const timeFilter = computed(() => readTimeFilter(route.query));
const latestDay = computed(() => defaultLeagueDay(props.latest));
const sessionDay = computed(() => timeFilter.value.kind === "session" ? timeFilter.value.day : latestDay.value);
const sessionDays = computed(() => timeFilter.value.kind === "session" ? timeFilter.value.days : 1);
const session = computed(() => timeFilter.value.kind === "session" ? timeFilter.value.session : undefined);
const rangeFrom = ref<Date | null>(null);
const rangeTo = ref<Date | null>(null);
const rangeError = ref("");

watch(timeFilter, (filter, before) => {
  if (filter.kind === "range" && before?.kind === "range" &&
      filter.from === before.from && filter.to === before.to) return;
  rangeFrom.value = filter.kind === "range" && filter.from !== null ? new Date(filter.from) : null;
  rangeTo.value = filter.kind === "range" && filter.to !== null ? new Date(filter.to) : null;
  rangeError.value = "";
}, { immediate: true });

function setFilter(filter: TimeFilter) {
  rangeError.value = "";
  if (filter.kind !== "range") {
    rangeFrom.value = null;
    rangeTo.value = null;
  }
  void router.push({ path: route.path, query: withTimeQuery(route.query, filter) });
}

function setSession(selected?: LeagueSession, days = sessionDays.value, day = sessionDay.value) {
  setFilter({ kind: "session", day, days, session: selected });
}

function setDay(event: Event) {
  const input = event.target as HTMLInputElement;
  const day = input.value || latestDay.value;
  if (!isLeagueDay(day)) {
    input.value = sessionDay.value;
    return;
  }
  input.value = day;
  setSession(session.value, sessionDays.value, day);
}

function applyRange() {
  const from = rangeFrom.value?.getTime() ?? null;
  const to = rangeTo.value?.getTime() ?? null;
  if (from == null && to == null) {
    rangeError.value = "请选择开始或结束时间。";
    return;
  }
  if (from != null && to != null && from > to) {
    rangeError.value = "结束时间须在开始时间之后或与其相同。";
    return;
  }
  setFilter({ kind: "range", from, to });
}

function onKeydown(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
  const target = event.target as HTMLElement | null;
  if (target?.closest("input, textarea, select, [contenteditable], .dp, .mc-panel")) return;
  if (event.key === "0") setFilter({ kind: "all" });
  const rolling = ROLLING_WINDOWS.find(({ key }) => key === event.key);
  if (rolling) setFilter({ kind: "hours", hours: rolling.hours, at: Date.now() });
  const selected = LEAGUE_SESSIONS.find(({ key }) => key === event.key);
  if (selected) setSession(selected);
}

onMounted(() => document.addEventListener("keydown", onKeydown));
onUnmounted(() => document.removeEventListener("keydown", onKeydown));
</script>

<template>
  <div class="filter-panel">
    <div class="filter-line">
      <span class="meta filter-caption">时间范围</span>
      <div class="tabs time-tabs" role="group" aria-label="时间范围快捷筛选">
        <button type="button" :class="{ active: timeFilter.kind === 'all' }" :aria-pressed="timeFilter.kind === 'all'" aria-keyshortcuts="0" @click="setFilter({ kind: 'all' })">
          全部 <kbd aria-hidden="true">0</kbd>
        </button>
        <button
          v-for="window in ROLLING_WINDOWS"
          :key="window.key"
          type="button"
          :class="{ active: timeFilter.kind === 'hours' && timeFilter.hours === window.hours }"
          :aria-pressed="timeFilter.kind === 'hours' && timeFilter.hours === window.hours"
          :aria-keyshortcuts="window.key"
          @click="setFilter({ kind: 'hours', hours: window.hours, at: Date.now() })"
        >
          近 {{ window.hours }} 小时 <kbd aria-hidden="true">{{ window.key }}</kbd>
        </button>
      </div>
    </div>
    <div class="filter-line">
      <label class="meta filter-caption" for="league-day">截至比赛日（北京时间）</label>
      <input id="league-day" class="league-date" type="date" max="9999-12-31" :value="sessionDay" @change="setDay" />
      <div class="tabs time-tabs" role="group" aria-label="比赛日数量">
        <button type="button" :class="{ active: timeFilter.kind === 'session' && sessionDays === 1 }" :aria-pressed="timeFilter.kind === 'session' && sessionDays === 1" @click="setSession(session, 1)">单个比赛日</button>
        <button type="button" :class="{ active: timeFilter.kind === 'session' && sessionDays === 7 }" :aria-pressed="timeFilter.kind === 'session' && sessionDays === 7" @click="setSession(session, 7)">近 7 个比赛日</button>
        <button v-if="sessionDay !== latestDay" type="button" @click="setSession(session, sessionDays, latestDay)">最新比赛日</button>
      </div>
    </div>
    <div class="filter-line">
      <span class="meta filter-caption">Valhalla 时段</span>
      <div class="tabs time-tabs" role="group" aria-label="比赛日分组">
        <button type="button" :class="{ active: timeFilter.kind === 'session' && !session }" :aria-pressed="timeFilter.kind === 'session' && !session" @click="setSession()">全天</button>
        <button
          v-for="item in LEAGUE_SESSIONS"
          :key="item.key"
          type="button"
          :class="{ active: session?.key === item.key }"
          :aria-pressed="session?.key === item.key"
          :aria-keyshortcuts="item.key"
          @click="setSession(item)"
        >
          {{ item.label }} <kbd aria-hidden="true">{{ item.key }}</kbd>
        </button>
      </div>
    </div>
    <div class="range filter-line">
      <span class="meta filter-caption">自定义（本地时间）</span>
      <DateTimePicker v-model="rangeFrom" placeholder="开始时间" :default-hour="0" :default-minute="0" />
      <DateTimePicker v-model="rangeTo" placeholder="结束时间" :default-hour="23" :default-minute="59" />
      <button type="button" class="action" @click="applyRange">应用区间</button>
      <button v-if="timeFilter.kind === 'range'" type="button" class="action" @click="setFilter({ kind: 'all' })">清除区间</button>
    </div>
    <p v-if="rangeError" class="filter-error" role="alert">{{ rangeError }}</p>
    <slot />
  </div>
</template>

<style scoped>
.filter-panel {
  display: grid;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--panel);
}

.filter-line,
.time-tabs {
  display: flex;
  flex-wrap: wrap;
}

.filter-line {
  align-items: center;
  gap: 8px;
  margin: 0;
}

.filter-caption {
  flex: 0 0 152px;
}

.time-tabs {
  padding: 0;
  background: transparent;
}

.time-tabs button {
  padding-inline: 10px;
}

.time-tabs button.active {
  outline: 1px solid var(--green);
  outline-offset: -1px;
}

.league-date {
  min-height: 36px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--cell);
  color: var(--text);
  color-scheme: dark;
  font: inherit;
}

.filter-error {
  margin: 0;
  color: var(--loss);
}

@media (max-width: 800px) {
  .league-date {
    min-height: 44px;
  }

  .filter-caption {
    flex-basis: 100%;
  }
}
</style>
