<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { formatScaled, scaledProduct } from '../../purchaseAmounts';
import { formatMoney } from '../../purchaseOrderDetailDisplay';
import { useOrderFormContext } from '../form-context';

/** 确认采购前的核对：已按供应商保存的草稿，加上本页填写的明细，按供应商合计 */
const {
  finalBatchReview,
  savedSupplierOrders,
  selectedSections,
  saving,
  closeFinalReview,
  confirmSavedSupplierOrders
} = useOrderFormContext();

const locked = computed(() => saving.value || Boolean(finalBatchReview.value?.uncertain));
const rows = computed(() => {
  const saved = savedSupplierOrders.value.map(order => ({
    id: order.id,
    name: order.order_number,
    suppliers: order.suppliers.join('、'),
    count: order.line_count,
    amount: order.total_amount
  }));
  const review = finalBatchReview.value;
  const filled = (review?.additionalSummary ?? []).map(item => ({
    id: item.supplierId,
    name: '本页填写',
    suppliers: item.supplier,
    count: item.count,
    amount: item.amount
  }));
  return [...saved, ...filled];
});
const totalText = computed(() => {
  let total = 0n;
  for (const row of rows.value) {
    const amount = scaledProduct(row.amount ?? '', '1');
    if (amount === null) return '待计算';
    total += amount;
  }
  return `¥ ${formatScaled(total)}`;
});
const lineCount = computed(() => rows.value.reduce((total, row) => total + row.count, 0));
</script>

<template>
  <AppWindowDialog
    v-if="finalBatchReview"
    :model-value="true"
    title="确认采购"
    :width="720"
    :min-width="290"
    :minimizable="false"
    :show-close="!locked"
    :close-on-click-modal="false"
    :close-on-press-escape="!locked"
    @update:model-value="value => value || closeFinalReview()"
  >
    <div class="mb-12px flex flex-wrap items-center justify-between gap-8px">
      <strong class="text-15px font-600">
        共 {{ lineCount }} 项，合计
        <span data-testid="review-total">{{ totalText }}</span>
      </strong>
      <span class="text-secondary">确认后生成各供应商的采购表草稿</span>
    </div>
    <p v-if="selectedSections && savedSupplierOrders.length" class="mb-12px">
      已按供应商保存的草稿将与本次所选分区的新增明细一起确认。
    </p>
    <ElTable :data="rows" row-key="id" max-height="460">
      <ElTableColumn v-if="savedSupplierOrders.length" prop="name" label="采购单" min-width="150" />
      <ElTableColumn label="供应商" min-width="240">
        <template #default="{ row }">{{ row.suppliers || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="明细" width="90" align="right">
        <template #default="{ row }">{{ row.count }} 项</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="150" align="right">
        <template #default="{ row }">{{ formatMoney(row.amount) }}</template>
      </ElTableColumn>
    </ElTable>
    <p v-if="finalBatchReview.skippedCount" class="mt-12px text-warning" data-testid="review-skipped">
      另有 {{ finalBatchReview.skippedCount }} 项没填数量或单价，这次不买，可以下一批再采购。
    </p>
    <p v-if="finalBatchReview.error" class="mt-12px text-danger" role="alert">{{ finalBatchReview.error }}</p>
    <template #footer>
      <div class="w-full flex justify-end gap-8px">
        <ElButton :disabled="locked" @click="closeFinalReview">返回修改</ElButton>
        <ElButton type="primary" :loading="saving" @click="confirmSavedSupplierOrders">确认采购</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
