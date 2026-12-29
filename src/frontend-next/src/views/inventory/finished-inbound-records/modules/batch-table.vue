<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedRecord } from '@/types/finishedReceipts';
import { quantity } from '@/views/workshop/finished-receipts/finished-display';
import FinishedPlacementFields from '../../FinishedPlacementFields.vue';
import type { PlacementState } from '../use-placement';

/** 一次交了几个颜色：每色一张原单，待入库时可以逐色改库位，也可以单独删除 */
const props = defineProps<{ state: PlacementState; readOnly: boolean }>();
const emit = defineEmits<{ show: [id: string]; remove: [row: FinishedRecord] }>();
const { batchRows, batchViewOnly, placementOptions, placementTarget } = props.state;

const confirmed = computed(() => batchViewOnly.value && placementTarget.value?.status === 'CONFIRMED');
const canDelete = (item: FinishedRecord) =>
  item.can_delete === true && (!props.readOnly || item.source_type === 'OFF_TASK');
const deletable = computed(() => batchRows.value.some(({ item }) => canDelete(item)));
</script>

<template>
  <ElTable :data="batchRows" row-key="id" data-testid="finished-batches">
    <ElTableColumn label="入库单号" min-width="150">
      <template #default="{ row }">
        <ElButton link type="primary" @click="emit('show', row.item.id)">{{ row.item.receipt_number }}</ElButton>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="item.product_name_snapshot" label="品名" min-width="120" show-overflow-tooltip />
    <ElTableColumn label="颜色" min-width="90" show-overflow-tooltip>
      <template #default="{ row }">{{ row.item.actual_color || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="本次入库" min-width="96" align="right">
      <template #default="{ row }">{{ quantity(row.item) }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="!batchViewOnly" class-name="placement-cell" min-width="600">
      <template #header>
        <div class="grid grid-cols-4 gap-20px">
          <span>成品仓</span>
          <span>库区</span>
          <span>库位</span>
          <span>每箱数量（选填）</span>
        </div>
      </template>
      <template #default="{ row }">
        <FinishedPlacementFields inline :placement="row.place" :options="placementOptions" />
      </template>
    </ElTableColumn>
    <template v-else>
      <template v-if="confirmed">
        <ElTableColumn label="仓库" min-width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ row.item.warehouse_name || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="库区" min-width="80" show-overflow-tooltip>
          <template #default="{ row }">{{ row.item.zone_name || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="库位" min-width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ row.item.location_number || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="每箱数量" min-width="84" align="right">
          <template #default="{ row }">{{ formatQuantity(row.item.quantity_per_box) }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn label="备注" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ row.item.remark || '—' }}</template>
      </ElTableColumn>
    </template>
    <ElTableColumn v-if="deletable" label="操作" width="72" fixed="right">
      <template #default="{ row }">
        <ElButton
          v-if="canDelete(row.item)"
          link
          type="danger"
          data-testid="delete-batch-item"
          @click="emit('remove', row.item)"
        >
          删除
        </ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
</template>

<style scoped lang="scss">
/* 表头已写明每一格填什么，行内不再重复标签 */
:deep(.placement-cell) {
  .el-form-item__label {
    display: none;
  }

  .fg-helper {
    margin-top: 4px;
    color: var(--erp-color-text-secondary);
    font-size: 12px;
  }
}
</style>
