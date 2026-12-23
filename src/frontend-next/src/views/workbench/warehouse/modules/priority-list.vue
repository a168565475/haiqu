<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import type { WarehouseOverview } from '@/types/warehouseWorkbench';
import { deadline, queueLabels } from '@/views/workbench/WarehouseWorkbenchDisplay';
import SectionState from '../../components/section-state.vue';

type PriorityRow = WarehouseOverview['priority'][number];

/** 按约定日期排出来最该先办的单据 */
const props = defineProps<{ rows: PriorityRow[]; today: string }>();
const emit = defineEmits<{ select: [row: PriorityRow] }>();

function dateTone({ date }: PriorityRow) {
  if (date && date < props.today) return 'text-danger';
  return date === props.today ? 'text-warning' : 'text-secondary';
}
const summary = (row: PriorityRow) => [queueLabels[row.queue].title, row.party].filter(Boolean).join(' · ');
</script>

<template>
  <PagePanel title="优先跟进" note="按约定日期" flush>
    <button
      v-for="row in rows"
      :key="row.queue + row.kind + row.id"
      type="button"
      class="priority-row"
      @click="emit('select', row)"
    >
      <span class="date-tag w-80px shrink-0 font-500" :class="dateTone(row)">
        {{ deadline(row.queue, row.date, today) }}
      </span>
      <span class="min-w-0">
        <strong class="font-500">{{ summary(row) }}</strong>
        <small class="block text-12px text-secondary">{{ row.task_number }} {{ row.number }}</small>
      </span>
    </button>
    <SectionState v-if="!rows.length" text="暂无需要跟进的到期单据。" />
  </PagePanel>
</template>

<style scoped lang="scss">
.priority-row {
  display: flex;
  width: 100%;
  gap: 12px;
  padding: 8px 16px;
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;

  & + & {
    border-top: 1px solid var(--erp-color-border);
  }

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }
}
</style>
