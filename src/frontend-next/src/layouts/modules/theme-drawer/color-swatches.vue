<script setup lang="ts">
/** 一排可点的颜色；空字符串表示跟页面一样的底色 */
defineProps<{ label: string; colors: readonly string[] }>();
const color = defineModel<string>({ required: true });
</script>

<template>
  <div class="flex flex-wrap items-center gap-10px">
    <button
      v-for="item in colors"
      :key="item"
      type="button"
      class="swatch"
      :class="{ 'is-active': color.toLowerCase() === item }"
      :style="{ '--swatch': item || 'var(--erp-color-surface)' }"
      :title="item || '跟页面一样'"
      :aria-label="`${label} ${item || '跟页面一样'}`"
      :aria-pressed="color.toLowerCase() === item"
      @click="color = item"
    ></button>
  </div>
</template>

<style scoped>
.swatch {
  width: 26px;
  height: 26px;
  border: 3px solid var(--erp-color-surface);
  border-radius: 50%;
  background: var(--swatch);
  box-shadow: 0 0 0 1px var(--erp-color-border-strong);
}

.swatch.is-active {
  box-shadow: 0 0 0 2px var(--erp-color-brand);
}
</style>
