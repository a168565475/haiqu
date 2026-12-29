<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import { materialSpecificationValue } from '@/utils/materialAttributes';
import { arrivalProgressQuantity, arrivalQuantity } from '@/utils/purchaseTrackingQuantities';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseTrackingArrival } from '@/types/purchaseTracking';
import RightBrace from '@/components/common/RightBrace.vue';
import { formatMoney, formatUnitPrice } from '../../purchaseOrderDetailDisplay';
import { arrivalTag, hasReturn, isDanger } from '../tracking-display';
import type { MaterialRow } from '../tracking-display';

/** 采购跟踪：没到齐的料，一格只放一样内容。按套买的料，单价、金额、交期合成一格 */
defineProps<{ showColors: boolean }>();

type Arrival = PurchaseTrackingArrival & Pick<MaterialRow, 'setRows'>;
const asArrival = (row: unknown) => row as Arrival;

const quantities: Array<{ label: string; width?: number; value: (row: Arrival) => string }> = [
  { label: '采购数量', width: 82, value: row => arrivalQuantity(row, 'ordered') },
  { label: '实际收货', value: row => arrivalQuantity(row, 'received') },
  { label: '合格数量', value: row => arrivalProgressQuantity(row, 'accepted') },
  { label: '待检数量', value: row => arrivalProgressQuantity(row, 'pending_quality') },
  { label: '退货数量', value: row => (hasReturn(row) ? arrivalProgressQuantity(row, 'return') : '0') }
];
</script>

<template>
  <ElTableColumn label="规格" min-width="100" class-name="material-cell">
    <template #default="{ row }">{{ materialSpecificationValue(row) }}</template>
  </ElTableColumn>
  <ElTableColumn v-if="showColors" label="产品颜色" min-width="72">
    <template #default="{ row }">
      <TaskColorSummary :products="row.products" :quantity-label="row.quantity_label" />
    </template>
  </ElTableColumn>
  <ElTableColumn label="供应商" min-width="116">
    <template #default="{ row }">
      <span :title="row.supplier_name">{{ row.supplier_name || '供应商待核对' }}</span>
    </template>
  </ElTableColumn>
  <ElTableColumn
    v-for="column in quantities"
    :key="column.label"
    :label="column.label"
    :min-width="column.width ?? 72"
    align="right"
    class-name="material-cell"
  >
    <template #default="{ row }">{{ column.value(asArrival(row)) }}</template>
  </ElTableColumn>
  <ElTableColumn label="未到数量" min-width="82" align="right" class-name="material-cell">
    <template #default="{ row }">
      <span class="font-500" :class="{ 'text-danger': isDanger(asArrival(row)) }">
        {{ arrivalQuantity(asArrival(row), 'unreceived') }}
      </span>
    </template>
  </ElTableColumn>
  <ElTableColumn prop="unit_price" label="采购单价" width="96" align="right">
    <template #default="{ row }">
      <template v-if="row.set_pricing?.whole_order">整单</template>
      <template v-else-if="row.set_pricing">
        <RightBrace v-if="row.setRows > 1" />
        <span :title="`按套买，共 ${formatQuantity(row.set_pricing.quantity, '套')}`">
          {{ formatUnitPrice(row.set_pricing.unit_price) }} 元/套
        </span>
        <div v-if="row.setRows > 1" class="text-secondary">× {{ formatQuantity(row.set_pricing.quantity, '套') }}</div>
      </template>
      <template v-else>{{ formatUnitPrice(row.unit_price) }}</template>
    </template>
  </ElTableColumn>
  <ElTableColumn prop="amount" label="采购金额" width="90" align="right">
    <template #default="{ row }">{{ formatMoney(row.set_pricing ? row.set_pricing.amount : row.amount) }}</template>
  </ElTableColumn>
  <ElTableColumn prop="delivery_date" label="采购交期" width="92">
    <template #default="{ row }">{{ row.delivery_date || '待核对' }}</template>
  </ElTableColumn>
  <ElTableColumn label="状态" width="92" fixed="right">
    <template #default="{ row }">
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
