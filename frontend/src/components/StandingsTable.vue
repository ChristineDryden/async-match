<script setup lang="ts">
import type { StandingRow } from "../types/match";
import { streakClass } from "../lib/format";

defineProps<{
  rows: StandingRow[];
  filterQuery: Record<string, string>;
  boardMode: "team" | "player";
}>();
</script>

<template>
  <table class="board">
    <thead>
      <tr>
        <th>#</th>
        <th class="team-h">球队 / 选手</th>
        <th>P</th>
        <th>W-L</th>
        <th>PCT</th>
        <th>胜率</th>
        <th>GB</th>
        <th>L5</th>
        <th>STRK</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.display + row.rank">
        <td class="rank">{{ row.rank }}</td>
        <td class="team">{{ row.team }} (<router-link class="player-link" :to="{ name: 'player', query: { ...filterQuery, name: row.player, board: boardMode === 'team' ? 'team' : undefined } }">{{ row.player }}</router-link>)</td>
        <td class="stat">{{ row.p }}</td>
        <td class="stat">{{ row.wl }}</td>
        <td class="stat">{{ row.pctDisplay }}</td>
        <td class="stat">{{ row.winRate }}</td>
        <td class="stat">{{ row.gbDisplay }}</td>
        <td class="stat">{{ row.l5 }}</td>
        <td class="stat" :class="streakClass(row.strk)">{{ row.strk }}</td>
      </tr>
    </tbody>
  </table>
</template>
