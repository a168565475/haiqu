<script setup lang="ts">
import { computed } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FactList from '@/components/page/fact-list.vue';
import type { MaterialReturnRecord } from '@/types/materialReturn';
import SourceColumns from './source-columns.vue';

const props = defineProps<{ detail?: MaterialReturnRecord }>();
const visible = defineModel<boolean>({ required: true });

const facts = computed(() => [
  { label: '生产任务单号', value: props.detail?.task_number },
  { label: '退料单号', value: props.detail?.return_number },
  { label: '登记人', value: props.detail?.actor_name },
  { label: '登记时间', value: formatDateTime(props.detail?.created_at) }
]);
const weighed = computed(() => props.detail?.lines.some(line => compactDecimal(line.weight_quantity) !== '—'));
</script>

<template>
  <AppWindowDialog v-model="visible" title="退料记录详情" width="88vw" :height="560">
    <div v-if="detail" class="flex-col gap-16px">
      <FactList class="grid-cols-4 grid! gap-x-24px!" :facts="facts" :label-width="84" />
      <ElTable :data="detail.lines" row-key="source_id">
        <SourceColumns :rows="detail.lines" show-section />
        <ElTableColumn v-if="weighed" label="实收重量（kg）" width="124" align="right">
          <template #default="{ row }">{{ compactDecimal(row.weight_quantity) }}</template>
        </ElTableColumn>
        <ElTableColumn label="退料数量" width="96" align="right" fixed="right">
          <template #default="{ row }">{{ compactDecimal(row.quantity) }}</template>
        </ElTableColumn>
      </ElTable>
    </div>
    <template #footer><ElButton @click="visible = false">关闭</ElButton></template>
  </AppWindowDialog>
</template>
