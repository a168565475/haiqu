<script setup lang="ts">
/** 单据：和合同那张纸一样，细线画的格子，左边是名目，右边是内容 */
defineProps<{ label?: string }>();
</script>

<template>
  <section class="slip" :aria-label="label"><slot /></section>
</template>

<style scoped lang="scss">
.slip {
  --line: var(--erp-color-border-strong);

  display: grid;
  align-self: start;
  border: solid var(--line);
  border-width: 1px 0 0 1px;
  background: var(--erp-color-surface);
  font-size: 13px;
  grid-template-columns: 84px minmax(0, 1fr) 84px minmax(0, 1fr);
  line-height: 22px;
}
</style>
