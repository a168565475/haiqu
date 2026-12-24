<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import type { WarehouseOverview } from '@/types/warehouseWorkbench';
import { queueLabels, rowIdentity } from '@/views/workbench/WarehouseWorkbenchDisplay';
import SectionState from '../../components/section-state.vue';
import UrgentRow from '../../components/urgent-row.vue';
import { urgency, waitText } from '../warehouse-flow';
import HandleLink from './handle-link.vue';

type PriorityRow = WarehouseOverview['priority'][number];

/** 该先办的单据：点单据看明细，点右边直接去办 */
defineProps<{ rows: PriorityRow[]; today: string }>();
const emit = defineEmits<{ select: [row: PriorityRow] }>();

const source = (row: PriorityRow) => [rowIdentity(row), row.product].filter(Boolean).join(' ');
const document = (row: PriorityRow) =>
  row.document_count === undefined ? row.number : `${row.document_count} 张领料单`;
</script>

<template>
  <PagePanel title="先办这几张" note="日期早的在前" flush>
    <UrgentRow
      v-for="row in rows"
      :key="row.queue + row.kind + row.id"
      :tag="waitText(row.queue, row.date, today)"
      :tone="urgency(row.queue, row.date, today)"
      :title="source(row)"
      :note="[queueLabels[row.queue].short, row.party, document(row)].filter(Boolean).join(' · ')"
      @open="emit('select', row)"
    >
      <template #action><HandleLink :queue="row.queue" :row="row" /></template>
    </UrgentRow>
    <SectionState v-if="!rows.length" text="暂无需要跟进的到期单据。" />
  </PagePanel>
</template>
