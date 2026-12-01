<script setup lang="ts">
import type { Match } from "../types/match";
import { formatTime } from "../lib/format";

defineProps<{
  matches: Match[];
  timeZone?: string;
}>();
</script>

<template>
  <p v-if="!matches.length" class="empty">该时间窗口内没有篮球比赛。</p>
  <article v-for="m in matches" :key="m.id" class="game">
    <div class="side" :class="{ winner: m.home_score > m.away_score, loser: m.home_score < m.away_score }">
      <div class="pname">{{ m.home_player }}</div>
      <div class="tname">{{ m.home_team }}</div>
    </div>
    <div class="scorebox">
      <div class="score">{{ m.home_score }} – {{ m.away_score }}</div>
      <div class="mid">{{ formatTime(m.date, timeZone) }} · #{{ m.id }}</div>
    </div>
    <div class="side away" :class="{ winner: m.away_score > m.home_score, loser: m.away_score < m.home_score }">
      <div class="pname">{{ m.away_player }}</div>
      <div class="tname">{{ m.away_team }}</div>
    </div>
  </article>
</template>
