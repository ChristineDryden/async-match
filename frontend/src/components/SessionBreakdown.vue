<script setup lang="ts">
import { computed } from "vue";
import { formatMargin, formatRecord } from "../lib/matchAnalysis";
import { LEAGUE_SESSIONS } from "../lib/leagueSessions";
import type { SessionStats } from "../types/match";

const props = defineProps<{
  sessions: SessionStats[];
  player?: string;
  windowLabel: string;
  activeSession?: string;
}>();

const rows = computed(() => props.sessions.map((row) => ({
  ...row, label: LEAGUE_SESSIONS.find(({ key }) => key === row.key)?.label ?? row.key,
})));
</script>

<template>
  <section class="section">
    <h2>三时段对比</h2>
    <p class="meta">{{ windowLabel }}<template v-if="player"> · 战绩和分差以 {{ player }} 为准</template></p>
    <div class="board-scroll">
      <table class="board">
        <thead>
          <tr>
            <th scope="col">时段（北京时间）</th>
            <th scope="col">场次</th>
            <th v-if="player" scope="col">战绩</th>
            <th v-if="player" scope="col">场均分差</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.key" :class="{ 'current-session': row.key === activeSession }">
            <th scope="row">{{ row.label }}</th>
            <td>{{ row.count }}</td>
            <td v-if="row.stats">{{ row.count ? formatRecord(row.stats.wins, row.stats.losses, row.stats.ties) : "—" }}</td>
            <td v-if="row.stats">{{ formatMargin(row.stats.margin) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.current-session th,
.current-session td {
  background: var(--raised);
}
</style>
