<script setup lang="ts">
defineProps<{
  error: Error;
  reset: () => void;
}>();
</script>

<template>
  <main class="wrap route-error">
    <h1>这一页没有加载出来</h1>
    <p class="meta">{{ error.message || "页面渲染中断" }}</p>
    <button type="button" class="action primary" @click="reset">再试一次</button>
  </main>
</template>
