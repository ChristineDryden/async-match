<script setup lang="ts">
import { formatTime } from "../lib/format";
import { LEAGUE_TIME_ZONE } from "../lib/leagueSessions";

defineProps<{
  latest: string | null;
  lastSyncedAt: string | null;
}>();
</script>

<template>
  <p class="meta freshness">
    <span>最新赛果 {{ latest ? formatTime(latest, LEAGUE_TIME_ZONE, true) : "暂无" }}</span>
    <span>最近同步 {{ lastSyncedAt ? formatTime(lastSyncedAt, LEAGUE_TIME_ZONE, true) : "暂无记录" }}</span>
    <span>北京时间</span>
  </p>
</template>

<style scoped>
.freshness {
  display: flex;
  flex-wrap: wrap;
  column-gap: 16px;
  row-gap: 4px;
  margin: 0;
}
</style>
