<script setup lang="ts">
/** 金额汇总：标签在左、金额靠右；divider 前加分隔线，strong 是这一块的结论 */
export interface AmountRow {
  label: string;
  value?: string | null;
  strong?: boolean;
  divider?: boolean;
  danger?: boolean;
}
defineProps<{ rows: AmountRow[] }>();
</script>

<template>
  <dl class="flex-col gap-6px">
    <div
      v-for="row in rows"
      :key="row.label"
      class="flex items-baseline justify-between gap-12px"
      :class="{ 'mt-4px border-t-1 border-line border-solid pt-10px': row.divider }"
    >
      <dt :class="row.strong ? 'font-600' : 'text-secondary'">{{ row.label }}</dt>
      <dd class="text-right tabular-nums" :class="{ 'text-18px font-600': row.strong, 'text-danger': row.danger }">
        {{ row.value || '—' }}
        <small class="text-12px text-secondary font-400">元</small>
      </dd>
    </div>
  </dl>
</template>
