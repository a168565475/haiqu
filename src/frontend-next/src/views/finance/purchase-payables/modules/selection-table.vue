<script setup lang="ts">
import {
  formatUnitPrice,
  inboundDates,
  listQuantityColumns,
  listQuantityText,
  payableTag,
  quantityText,
  statusLabels,
  unitText
} from '../payable-display';
import {
  basisQuantity,
  selectionBasisText,
  selectionReferencePrice,
  selectionTotal,
  spanSelectionPricing
} from '../selection-rows';
import type { PayableSelection, SelectionDisplayRow } from '../use-payable-selection';
import MaterialSpecification from './material-specification.vue';

/** 一家供应商的所选明细：左边是收货情况，右边填结算依据和核定单价 */
const props = defineProps<{ rows: SelectionDisplayRow[]; selection: PayableSelection }>();
const { selectionRecords, selectionSaving } = props.selection;

const recordOf = (row: SelectionDisplayRow) => selectionRecords.value[row.payable_id];
const termText = (row: SelectionDisplayRow) => {
  const months = recordOf(row)?.payment_term_months;
  return months ? `${months} 个月` : '—';
};
function statusText(row: SelectionDisplayRow) {
  if (row.covered_by_opening) return payableTag(row).label;
  if (row.package_summary?.whole_order && recordOf(row)?.status === 'WAITING_PRICE') {
    return row.pricingLine?.package?.state === 'READY' ? '待核对' : payableTag(row).label;
  }
  return statusLabels[recordOf(row)?.status ?? row.status];
}
const savedPrice = (row: SelectionDisplayRow) =>
  row.legacy_package ? '—' : formatUnitPrice((row.pricingLine ?? row).unit_price, row.pricingLine ?? row);
</script>

<template>
  <ElTable :data="rows" row-key="id" :span-method="spanSelectionPricing" class="pricing-table">
    <ElTableColumn prop="production_task_number" label="生产任务单号" width="112" show-overflow-tooltip />
    <ElTableColumn label="入库日期" width="94" show-overflow-tooltip>
      <template #default="{ row }">{{ inboundDates(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="displayName" label="物料信息" min-width="120" show-overflow-tooltip />
    <ElTableColumn label="规格" min-width="104">
      <template #default="{ row }"><MaterialSpecification :row="row" /></template>
    </ElTableColumn>
    <ElTableColumn prop="displayColor" label="颜色" width="60" show-overflow-tooltip />
    <ElTableColumn
      v-for="column in listQuantityColumns"
      :key="column.field"
      :label="column.label"
      width="80"
      align="right"
      show-overflow-tooltip
    >
      <template #default="{ row }">{{ listQuantityText(row, column.field) }}</template>
    </ElTableColumn>
    <ElTableColumn label="应付状态" width="84" show-overflow-tooltip>
      <template #default="{ row }">
        <span :title="recordOf(row)?.blocked_reason ?? undefined">{{ statusText(row) }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="账期" width="66">
      <template #default="{ row }">{{ termText(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="到期月份" width="80">
      <template #default="{ row }">{{ recordOf(row)?.due_month || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn prop="settlement_basis" label="结算依据" width="164" fixed="right">
      <template #default="{ row }">
        <div v-if="row.draft && row.settlementOptions" class="flex-col gap-4px">
          <ElSelect
            v-model="row.draft.settlement_basis"
            :aria-label="`第${row.inputNumber}行结算依据`"
            placeholder="待选择"
            size="small"
            :disabled="selectionSaving"
            @change="row.draft.selection_quantity = basisQuantity(row.settlementOptions, $event)"
          >
            <ElOption
              v-if="row.settlementOptions.canChooseOrder"
              value="ORDER"
              :label="`按订单 ${quantityText(row.settlementOptions.order_limit, row.settlementOptions.receipt_unit)}`"
            />
            <ElOption
              v-if="row.settlementOptions.canChooseAccepted"
              value="ACCEPTED"
              :label="`按合格实收 ${quantityText(row.settlementOptions.accepted_option, row.settlementOptions.receipt_unit)}`"
            />
            <ElOption value="AGREED" :label="row.settlementOptions.wholeOrder ? '按谈好的金额' : '按双方约定'" />
          </ElSelect>
          <ElInput
            v-if="row.draft.settlement_basis === 'AGREED' && !row.settlementOptions.wholeOrder"
            v-model="row.draft.selection_quantity"
            size="small"
            inputmode="decimal"
            :aria-label="`第${row.inputNumber}行本次结算数量`"
            placeholder="结算数量"
            :disabled="selectionSaving"
          >
            <template #suffix>{{ unitText(row.settlementOptions.receipt_unit) }}</template>
          </ElInput>
          <ElInput
            v-if="row.settlementOptions.needsReference && row.draft.settlement_basis === 'AGREED'"
            v-model="row.draft.short_delivery_reference"
            size="small"
            maxlength="500"
            placeholder="供应商终交依据"
            :aria-label="`第${row.inputNumber}行供应商终交依据`"
            :disabled="selectionSaving"
          />
        </div>
        <span v-else>{{ selectionBasisText(row, row.pricingLine ?? row) }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn
      prop="reference_unit_price"
      label="采购参考单价"
      width="108"
      align="right"
      fixed="right"
      show-overflow-tooltip
    >
      <template #default="{ row }">{{ selectionReferencePrice(row, row.pricingLine ?? row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="amount" label="总价" width="112" align="right" fixed="right" show-overflow-tooltip>
      <template #default="{ row }">{{ selectionTotal(row, row.pricingLine ?? row, row.displayedAmount) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="unit_price" label="核定单价" width="124" fixed="right">
      <template #default="{ row }">
        <ElInput
          v-if="row.draft"
          v-model="row.draft.unit_price"
          size="small"
          inputmode="decimal"
          :aria-label="`第${row.inputNumber}行核定单价`"
          :disabled="selectionSaving"
          :placeholder="row.draft.defaultUnitPrice ? `默认 ${row.draft.defaultUnitPrice}` : '请输入单价'"
        >
          <template #suffix>/{{ unitText(row.draft.price_unit_text) }}</template>
        </ElInput>
        <span v-else>{{ savedPrice(row) }}</span>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
