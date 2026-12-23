<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import type { MaterialTrackingDetail } from '@/types/materialTracking';
import { columns } from '../tracking-stages';
import type { SelectedStage } from '../use-tracking-detail';

const props = defineProps<{
  selected: SelectedStage | null;
  detail: MaterialTrackingDetail | null;
  error: string;
}>();
const emit = defineEmits<{ close: [] }>();

const title = computed(() => {
  if (!props.selected) return '';
  const { row, section } = props.selected;
  return [row.task_number, row.product_name, columns[section]].join(' · ');
});

/** 喷塑厂家同时列出交喷塑和回厂两种批次，其余环节只列自己的批次 */
const detailBatches = computed(() => {
  if (!props.selected || !props.detail) return [];
  const { section } = props.selected;
  const kinds: string[] = section === 'coating_factories' ? ['coating_dispatch', 'coating_receipt'] : [section];
  return props.detail.batches.filter(batch => kinds.includes(batch.kind));
});
const showColors = computed(() => detailBatches.value.some(batch => batch.products?.length));

function handleVisible(visible: boolean) {
  if (!visible) emit('close');
}
</script>

<template>
  <AppWindowDialog
    :model-value="selected !== null"
    :title="title"
    :width="1100"
    destroy-on-close
    @update:model-value="handleVisible"
  >
    <div v-if="error" role="alert">{{ error }}</div>
    <div v-else-if="!detail" role="status">正在读取明细…</div>
    <p v-else-if="selected?.section === 'packaging_requirements'" class="whitespace-pre-wrap break-words">
      {{ detail.packaging_requirements }}
    </p>
    <div v-else class="flex-col gap-16px">
      <ElTable
        v-if="selected?.section === 'fabric_arrival' && detail.fabrics.length"
        :data="detail.fabrics"
        max-height="240"
      >
        <ElTableColumn label="布料规格" prop="material" min-width="200" show-overflow-tooltip />
        <ElTableColumn label="需求量" width="125" align="right">
          <template #default="{ row }">{{ formatQuantity(row.required, row.unit) }}</template>
        </ElTableColumn>
        <ElTableColumn label="累计入库" width="125" align="right">
          <template #default="{ row }">{{ formatQuantity(row.total_received, row.unit) }}</template>
        </ElTableColumn>
        <ElTableColumn label="首次到齐日" width="130">
          <template #default="{ row }">{{ row.arrived_on || '未到齐' }}</template>
        </ElTableColumn>
      </ElTable>
      <ElTable :data="detailBatches" empty-text="暂无可核对的批次" max-height="360">
        <ElTableColumn label="业务日期" width="112">
          <template #default="{ row }">{{ row.date || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn v-if="selected?.section === 'coating_factories'" label="环节" width="94">
          <template #default="{ row }">{{ row.kind === 'coating_dispatch' ? '交喷塑' : '喷塑回厂' }}</template>
        </ElTableColumn>
        <ElTableColumn label="原单编号" prop="number" min-width="145" show-overflow-tooltip />
        <ElTableColumn v-if="showColors" label="产品颜色" min-width="140">
          <template #default="{ row }">
            <TaskColorSummary :products="row.products" quantity-label="订单量" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="厂家／线号" prop="party" min-width="128" show-overflow-tooltip />
        <ElTableColumn label="材料／工序" prop="material" min-width="140" show-overflow-tooltip />
        <ElTableColumn label="数量" width="110" align="right">
          <template #default="{ row }">{{ formatQuantity(row.quantity, row.unit) }}</template>
        </ElTableColumn>
        <ElTableColumn label="说明" prop="note" min-width="110" show-overflow-tooltip />
      </ElTable>
    </div>
  </AppWindowDialog>
</template>
