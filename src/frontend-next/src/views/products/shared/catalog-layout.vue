<script setup lang="ts">
/** 品名维护页的左右两栏：左边选品名，右边改内容，两边各自滚动 */
defineProps<{ label: string; sideLabel: string }>();
defineSlots<{ side: () => unknown; default: () => unknown }>();
</script>

<template>
  <section class="h-full min-h-0 flex gap-12px" :aria-label="label">
    <aside class="catalog-pane w-232px flex-none gap-8px p-12px" :aria-label="sideLabel"><slot name="side" /></aside>
    <div class="catalog-pane min-w-0 flex-1"><slot /></div>
  </section>
</template>

<style scoped lang="scss">
.catalog-pane {
  display: flex;
  min-height: 0;
  flex-direction: column;
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
  box-shadow: 0 1px 2px rgb(0 21 41 / 6%);
}
</style>
