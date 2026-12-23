<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import {
  purchaseMaterialColor,
  purchaseMaterialName,
  purchaseMaterialSpecification
} from '../../purchaseMaterialDisplay';
import { setPriceText } from '../../purchaseSetPricing';
import { useOrderFormContext } from '../form-context';
import { asLine, purchaseLineKey } from '../group-lines';
import { isWeightLine } from '../line-quantity';
import { disablePastDeliveryDate } from '../use-bulk-terms';

/** 按供应商保存前核对：可以补单价和交期，没填单价的跳过 */
const {
  supplierBatchReview,
  reviewedPurchaseLines,
  reviewedPurchaseTotal,
  effectivePurchaseQuantity,
  purchasePriceUnit,
  updateSupplierReviewPrice,
  updateSupplierReviewDate,
  closeSupplierBatchReview,
  confirmSupplierBatch
} = useOrderFormContext();
</script>

<template>
  <AppWindowDialog
    v-if="supplierBatchReview"
    :model-value="true"
    title="保存供应商采购"
    :width="1000"
    :min-width="290"
    :minimizable="false"
    :close-on-click-modal="false"
    @update:model-value="value => value || closeSupplierBatchReview()"
  >
    <div class="mb-12px flex flex-wrap items-center justify-between gap-8px">
      <strong class="text-15px font-600">{{ supplierBatchReview.supplierName }}</strong>
      <span class="text-secondary">单价留空或填 0 的物料会跳过</span>
    </div>
    <ElTable :data="supplierBatchReview.lines" :row-key="purchaseLineKey" max-height="460">
      <ElTableColumn label="品名" min-width="160">
        <template #default="{ row }">
          <strong class="font-500">{{ purchaseMaterialName(row) }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="140">
        <template #default="{ row }">{{ purchaseMaterialSpecification(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="100">
        <template #default="{ row }">{{ row.material_color || purchaseMaterialColor(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="采购数量" width="130" align="right">
        <template #default="{ row }">
          {{ effectivePurchaseQuantity(asLine(row)) }} {{ isWeightLine(asLine(row)) ? 'kg' : row.source_unit_text }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="单价" width="170">
        <template #default="{ row, $index }">
          <span v-if="row.set_pricing">{{ setPriceText(asLine(row)) }}</span>
          <ElInput
            v-else
            :model-value="row.unit_price"
            inputmode="decimal"
            maxlength="24"
            placeholder="填写单价"
            :aria-label="`第 ${$index + 1} 行单价`"
            @update:model-value="updateSupplierReviewPrice(asLine(row), $event)"
          >
            <template #suffix>{{ purchasePriceUnit(asLine(row)) }}</template>
          </ElInput>
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购交期" width="164">
        <template #default="{ row, $index }">
          <ElDatePicker
            class="review-date"
            :model-value="row.delivery_date"
            type="date"
            format="YYYY-MM-DD"
            value-format="YYYY-MM-DD"
            :disabled-date="disablePastDeliveryDate"
            placeholder="选择交期"
            :aria-label="`第 ${$index + 1} 行采购交期`"
            @update:model-value="updateSupplierReviewDate(asLine(row), $event)"
          />
        </template>
      </ElTableColumn>
    </ElTable>
    <p v-if="supplierBatchReview.error" class="mt-12px text-danger" role="alert">{{ supplierBatchReview.error }}</p>
    <template #footer>
      <div class="w-full flex flex-wrap items-center justify-end gap-8px">
        <span class="mr-auto">
          本次采购 {{ reviewedPurchaseLines.length }} 项
          <strong class="ml-8px text-15px font-600">¥ {{ reviewedPurchaseTotal }}</strong>
        </span>
        <ElButton @click="closeSupplierBatchReview">取消</ElButton>
        <ElButton type="primary" @click="confirmSupplierBatch">保存待确认</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.el-table :deep(.review-date) {
  width: 100%;
}
</style>
