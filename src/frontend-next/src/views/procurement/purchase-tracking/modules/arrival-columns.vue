<script setup lang="ts">
import { arrivalProgressQuantity, arrivalQuantity } from '@/utils/purchaseTrackingQuantities';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseTrackingArrival } from '@/types/purchaseTracking';
import { formatMoney, formatUnitPrice } from '../../purchaseOrderDetailDisplay';
import { arrivalTag, hasReturn, isDanger } from '../tracking-display';
import type { TrackingItem } from '../tracking-display';
import MaterialCell from './material-cell.vue';

/** 采购跟踪：没到齐的料 */
defineProps<{ showColors: boolean }>();
const emit = defineEmits<{ showMaterial: [row: TrackingItem, cell: HTMLElement]; hideMaterial: [] }>();

const asArrival = (row: unknown) => row as PurchaseTrackingArrival;
</script>

<template>
  <ElTableColumn prop="task_number" label="生产订单 / 产品" width="128" fixed="left">
    <template #default="{ row }">
      <div data-testid="tracking-order">
        <div class="ellipsis-text font-500" :title="row.task_number">{{ row.task_number }}</div>
        <div class="ellipsis-text text-secondary" :title="row.product_name || '产品待核对'">
          {{ row.product_name || '产品待核对' }}
        </div>
      </div>
    </template>
  </ElTableColumn>
  <ElTableColumn prop="supplier_name" label="供应商 / 第几次下单" min-width="116">
    <template #default="{ row }">
      <div class="ellipsis-text" :title="row.supplier_name">{{ row.supplier_name || '供应商待核对' }}</div>
      <div class="text-secondary">{{ row.batch_number === null ? '次数待核对' : `第 ${row.batch_number} 次` }}</div>
    </template>
  </ElTableColumn>
  <ElTableColumn label="材料 / 规格" min-width="114" class-name="material-cell">
    <template #default="{ row }">
      <MaterialCell
        :row="asArrival(row)"
        @show="emit('showMaterial', asArrival(row), $event)"
        @hide="emit('hideMaterial')"
      />
    </template>
  </ElTableColumn>
  <ElTableColumn v-if="showColors" label="产品颜色" min-width="76">
    <template #default="{ row }">
      <TaskColorSummary :products="row.products" :quantity-label="row.quantity_label" />
    </template>
  </ElTableColumn>
  <ElTableColumn label="采购数量" min-width="74" align="right" class-name="material-cell">
    <template #default="{ row }">{{ arrivalQuantity(asArrival(row), 'ordered') }}</template>
  </ElTableColumn>
  <ElTableColumn label="实际收货" min-width="74" align="right" class-name="material-cell">
    <template #default="{ row }">{{ arrivalQuantity(asArrival(row), 'received') }}</template>
  </ElTableColumn>
  <ElTableColumn label="合格数量" min-width="74" align="right" class-name="material-cell">
    <template #default="{ row }">{{ arrivalProgressQuantity(asArrival(row), 'accepted') }}</template>
  </ElTableColumn>
  <ElTableColumn label="待检数量" min-width="74" align="right" class-name="material-cell">
    <template #default="{ row }">{{ arrivalProgressQuantity(asArrival(row), 'pending_quality') }}</template>
  </ElTableColumn>
  <ElTableColumn label="退货数量" min-width="74" align="right" class-name="material-cell">
    <template #default="{ row }">
      {{ hasReturn(asArrival(row)) ? arrivalProgressQuantity(asArrival(row), 'return') : '0' }}
    </template>
  </ElTableColumn>
  <ElTableColumn label="未到数量" min-width="74" align="right" class-name="material-cell">
    <template #default="{ row }">
      <span class="font-500" :class="{ 'text-danger': isDanger(asArrival(row)) }">
        {{ arrivalQuantity(asArrival(row), 'unreceived') }}
      </span>
    </template>
  </ElTableColumn>
  <ElTableColumn label="采购金额 / 单价" min-width="114" align="right">
    <template #default="{ row }">
      <div>{{ formatMoney(row.amount) }}</div>
      <div class="text-secondary">{{ formatUnitPrice(row.unit_price) }}</div>
    </template>
  </ElTableColumn>
  <ElTableColumn label="采购交期 / 状态" width="122" fixed="right">
    <template #default="{ row }">
      <div>{{ row.delivery_date || '待核对' }}</div>
      <StatusTag
        :tone="arrivalTag(asArrival(row)).tone"
        :label="arrivalTag(asArrival(row)).label"
        :class="{ 'is-urgent': arrivalTag(asArrival(row)).urgent }"
        :title="arrivalTag(asArrival(row)).label"
        data-testid="tracking-status"
      />
    </template>
  </ElTableColumn>
</template>
