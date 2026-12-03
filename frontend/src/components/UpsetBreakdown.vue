<script setup lang="ts">
import { computed } from "vue";
import { formatTime } from "../lib/format";
import { LEAGUE_TIME_ZONE } from "../lib/leagueSessions";
import type { UpsetFrequency, UpsetRound, UpsetRoundResult, UpsetSummary } from "../types/match";

const props = defineProps<{ summary: UpsetSummary; rounds: UpsetRound[] }>();

const resultLabels: Record<UpsetRoundResult, string> = {
  two_upsets: "两场爆冷",
  one_upset: "一场爆冷",
  no_upset: "无爆冷",
  upset_pending: "一场爆冷 · 另一场待判定",
  unknown: "交手样本不足",
  incomplete: "场次异常",
};
const mainResults = ["two_upsets", "one_upset", "no_upset"] as const;
const otherResults = ["upset_pending", "unknown", "incomplete"] as const;
const dayLabels = {
  upset: "当日已出现爆冷",
  no_upset: "当日已收录的组均无爆冷",
  unknown: "当日有分组待判定",
};

const forecast = computed(() => props.summary.forecast);
const conditional = computed(() => forecast.value?.conditional?.samples ? forecast.value.conditional : null);
const estimate = computed(() => conditional.value ?? forecast.value?.baseline);
const knownDays = computed(() => (forecast.value?.day_counts.no_upset ?? 0) + (forecast.value?.day_counts.upset ?? 0));
const additionalResults = computed(() => otherResults.filter((result) => props.summary.round_result_counts[result]));

function percent(value: number | null) {
  return value === null ? "—" : `${(value * 100).toFixed(1)}%`;
}

function rate(frequency: UpsetFrequency | undefined) {
  return percent(frequency?.samples ? frequency.upsets / frequency.samples : null);
}
</script>

<template>
  <p v-if="!forecast" class="empty">所选时间范围内暂无赛果。</p>
  <template v-else>
    <div class="upset-summary">
      <section class="upset-metric">
        <h2>所选范围</h2>
        <dl class="upset-totals">
          <div v-for="result in mainResults" :key="result">
            <dt><span class="upset-badge" :data-result="result">{{ resultLabels[result] }}</span></dt>
            <dd>{{ summary.round_result_counts[result] ?? 0 }} 组</dd>
          </div>
        </dl>
        <ul v-if="additionalResults.length" class="meta upset-extra">
          <li v-for="result in additionalResults" :key="result">
            {{ summary.round_result_counts[result] }} 组{{ resultLabels[result] }}
          </li>
        </ul>
      </section>
      <section class="upset-metric">
        <h2>同一比赛日内下一组爆冷估计</h2>
        <strong>{{ estimate?.samples ? rate(estimate) : "历史样本不足" }}</strong>
        <p class="meta">
          {{ dayLabels[forecast.day_status] }}
          <template v-if="forecast.streak === 0"> · 最近一组有爆冷</template>
          <template v-else-if="forecast.streak !== null"> · 已知连续 {{ forecast.streak }} 组无爆冷</template>
          <template v-else> · 最近一组待判定</template>
        </p>
        <p v-if="conditional" class="meta">同样情况下，历史上有 {{ conditional.upsets }} / {{ conditional.samples }} 组爆冷</p>
        <p v-if="forecast.baseline.samples" class="meta">
          同日下一组基准 {{ rate(forecast.baseline) }}（{{ forecast.baseline.upsets }} / {{ forecast.baseline.samples }} 组）
        </p>
      </section>
      <section class="upset-metric">
        <h2>历史比赛日</h2>
        <strong v-if="knownDays">{{ forecast.day_counts.no_upset ?? 0 }} / {{ knownDays }} 日无爆冷</strong>
        <strong v-else>历史样本不足</strong>
        <p class="meta">
          起点所在比赛日之前，三个时段都有赛果的日期中，{{ forecast.day_counts.unknown ?? 0 }} 日待判定。
        </p>
      </section>
    </div>
    <p class="meta upset-note">
      估算起点为 {{ formatTime(forecast.as_of, LEAGUE_TIME_ZONE, true) }}（北京时间），归属 {{ forecast.league_day }} 比赛日。
      比赛日从 06:00 开始，估算使用该组及此前的已入库赛果。
    </p>

    <section class="section">
      <h2>分组赛果</h2>
      <p class="meta">同一开赛时间的一场或两场比赛为一组。开赛前双方交手胜率较低的一方赢球，记为爆冷。</p>
      <div class="board-scroll">
        <table class="board upset-board">
          <thead>
            <tr>
              <th scope="col">开赛时间（北京时间）</th>
              <th scope="col">分组结果</th>
              <th scope="col">交手赛果 · 赛前胜率</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="round in rounds" :key="round.date">
              <th scope="row"><time :datetime="round.date">{{ formatTime(round.date, LEAGUE_TIME_ZONE, true) }}</time></th>
              <td>
                <span class="upset-badge" :data-result="round.result">{{ resultLabels[round.result] }}</span>
                <span class="meta upset-match-count">{{ round.matches.length }} 场比赛</span>
              </td>
              <td>
                <ul class="upset-matches">
                  <li v-for="match in round.matches" :key="match.id">
                    <span>{{ match.home_player || "未知选手" }} {{ match.home_score }}–{{ match.away_score }} {{ match.away_player || "未知选手" }}</span>
                    <span class="meta">
                      <template v-if="match.prior_games">
                        {{ percent(match.home_rate) }} / {{ percent(match.away_rate) }} · {{ match.prior_games }} 场交手
                      </template>
                      <template v-else>暂无交手记录</template>
                      <strong v-if="match.status === 'upset'" class="upset-mark">爆冷</strong>
                    </span>
                  </li>
                </ul>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </template>
</template>

<style scoped>
.upset-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 8px;
}

.upset-metric {
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--panel);
}

.upset-metric h2 {
  margin: 0 0 6px;
  font-size: 14px;
}

.upset-metric > strong {
  font-size: 20px;
}

.upset-metric .meta {
  margin: 5px 0 0;
}

.upset-note {
  margin-top: 8px;
}

.upset-totals {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0;
}

.upset-totals > div {
  flex: 1 0 max-content;
}

.upset-totals dd {
  margin: 4px 0 0;
  font-weight: 700;
}

.upset-extra {
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}

.upset-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--raised);
  color: var(--muted);
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.upset-badge[data-result="one_upset"],
.upset-badge[data-result="upset_pending"] {
  background: #50361f;
  color: #ffda9b;
}

.upset-badge[data-result="two_upsets"] {
  background: #542c3e;
  color: #ffc0d4;
}

.upset-match-count {
  display: block;
  margin-top: 2px;
}

.upset-matches {
  display: grid;
  gap: 8px;
  margin: 8px 0;
  padding: 0;
  list-style: none;
  text-align: left;
  white-space: normal;
}

.upset-matches li {
  display: grid;
  gap: 2px;
}

.upset-mark {
  color: #ffda9b;
  font-weight: 700;
}

.upset-matches .upset-mark {
  margin-left: 6px;
}
</style>
