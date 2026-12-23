<script setup lang="ts">
import type { WarehouseActivity } from '@/types/warehouseWorkbench';
import { queueLabels } from '@/views/workbench/WarehouseWorkbenchDisplay';
import SectionState from '../../components/section-state.vue';

/** 本期已经办理的收发记录 */
defineProps<{ records: WarehouseActivity }>();
const shortName = (queue: keyof typeof queueLabels) => queueLabels[queue].short;
</script>

<template>
  <p class="mb-8px text-secondary">{{ records.start_date }} 至 {{ records.end_date }}</p>
  <SectionState v-if="!records.records.length" text="本期暂无收发记录。" />
  <ElTable v-else :data="records.records" max-height="520">
    <ElTableColumn label="生产任务单号" min-width="136">
      <template #default="{ row }">
        <span class="font-500">{{ row.task_number || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="来源单号" min-width="136">
      <template #default="{ row }">{{ row.number || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="车间 / 往来单位" min-width="130">
      <template #default="{ row }">{{ row.party || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn prop="date" label="办理日期" width="112" />
    <ElTableColumn label="业务类型" width="96">
      <template #default="{ row }">{{ shortName(row.queue) }}</template>
    </ElTableColumn>
    <ElTableColumn label="收发明细" min-width="200">
      <template #default="{ row }">{{ row.description || '—' }}</template>
    </ElTableColumn>
  </ElTable>
</template>
