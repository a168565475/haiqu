<script setup lang="ts">
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { batchProduct, rowQuantity, specification } from '@/views/workshop/semi-receipts/receipt-display';
import ReceiptBatchColors from '../../ReceiptBatchColors.vue';

const batchProducts = (row: SemiReceiptRecord) => (row.batch_items ?? []).map(batchProduct);
</script>

<template>
  <ElTableColumn prop="product" label="产品" min-width="112" show-overflow-tooltip />
  <ElTableColumn label="颜色" min-width="88">
    <template #default="{ row }">
      <ReceiptBatchColors v-if="row.batch_items?.length" :products="batchProducts(row)" />
      <div v-else class="ellipsis-text" :title="row.attributes.color">{{ row.attributes.color || '—' }}</div>
    </template>
  </ElTableColumn>
  <ElTableColumn label="材质 / 规格" min-width="124">
    <template #default="{ row }">
      <div class="ellipsis-text" :title="row.attributes.material">{{ row.attributes.material || '—' }}</div>
      <div class="ellipsis-text text-12px text-secondary" :title="specification(row.attributes)">
        {{ specification(row.attributes) }}
      </div>
    </template>
  </ElTableColumn>
  <ElTableColumn label="品类 / 加工阶段" min-width="112">
    <template #default="{ row }">
      <div class="ellipsis-text">{{ row.attributes.category || '—' }}</div>
      <div class="ellipsis-text text-12px text-secondary" :title="row.stage">{{ row.stage || '—' }}</div>
    </template>
  </ElTableColumn>
  <ElTableColumn label="数量" min-width="84" align="right">
    <template #default="{ row }">{{ rowQuantity(row) }}</template>
  </ElTableColumn>
</template>
