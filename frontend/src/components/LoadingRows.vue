<template>
  <div class="skeleton" aria-busy="true" aria-label="正在加载">
    <div v-for="n in 6" :key="n" class="skeleton-row"></div>
  </div>
</template>
