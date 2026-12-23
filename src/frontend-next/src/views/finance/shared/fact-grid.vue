<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router';

/** 详情窗口里的资料：标签在上、内容在下，按宽度排 2 到 5 列 */
export interface GridFact {
  label: string;
  value?: string | number | null;
  /** 长内容占整行 */
  wide?: boolean;
  tone?: 'warning' | 'danger' | '';
  /** 可以点开的内容 */
  to?: RouteLocationRaw | null;
  /** 点开的是窗口而不是页面 */
  open?: () => void;
}
defineProps<{ facts: GridFact[] }>();
defineSlots<{ default?: () => unknown }>();
</script>

<template>
  <dl class="fact-grid">
    <div v-for="fact in facts" :key="fact.label" :class="{ 'is-wide': fact.wide }">
      <dt>{{ fact.label }}</dt>
      <dd :class="fact.tone ? `text-${fact.tone}` : ''" :title="String(fact.value ?? '')">
        <RouterLink v-if="fact.to" class="text-link" :to="fact.to">{{ fact.value }}</RouterLink>
        <ElButton v-else-if="fact.open" link type="primary" @click="fact.open">{{ fact.value }}</ElButton>
        <template v-else>
          {{ fact.value === null || fact.value === undefined || fact.value === '' ? '—' : fact.value }}
        </template>
      </dd>
    </div>
    <slot />
  </dl>
</template>

<style scoped lang="scss">
.fact-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 12px 16px;

  :deep(dt) {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    line-height: 18px;
  }

  :deep(dd) {
    overflow-wrap: anywhere;
    line-height: 22px;
    font-variant-numeric: tabular-nums;
  }

  .text-link {
    color: var(--erp-color-selected-text);
  }

  .is-wide {
    grid-column: 1 / -1;
  }
}
</style>
