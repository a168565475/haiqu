<script setup lang="ts">
import { useRouter } from 'vue-router';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseBatchSummary } from '@/types/purchaseGroup';
import { formatMoney } from '../../purchaseOrderDetailDisplay';
import { batchStatusTag } from '../progress-line';

/** 下单记录。草稿回到包材填写页继续填 */
defineProps<{ batches: PurchaseBatchSummary[] }>();

const router = useRouter();
const asBatch = (row: unknown) => row as PurchaseBatchSummary;

function resumePackaging(batch: PurchaseBatchSummary) {
  router.push({ name: 'packaging-purchase-batch', query: { batch_session_id: batch.batch_session_id } });
}
</script>

<template>
  <ElTable :data="batches" row-key="id" data-testid="batch-table" empty-text="还没下过单。">
    <ElTableColumn label="次数" width="88">
      <template #default="{ row }">第 {{ row.batch_number }} 次</template>
    </ElTableColumn>
    <ElTableColumn prop="order_number" label="采购单号" min-width="170" />
    <ElTableColumn label="类型" min-width="100">
      <template #default="{ row }">{{ row.batch_type === 'SUPPLEMENT' ? '补料' : '正常采购' }}</template>
    </ElTableColumn>
    <ElTableColumn label="履约状态" min-width="110">
      <template #default="{ row }"><StatusTag v-bind="batchStatusTag(asBatch(row))" /></template>
    </ElTableColumn>
    <ElTableColumn label="采购金额" min-width="140" align="right">
      <template #default="{ row }">{{ formatMoney(row.total_amount) }} {{ row.currency_code_snapshot }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="260" fixed="right">
      <template #default="{ row }">
        <ElButton link type="primary" @click="router.push({ name: 'purchase-order-detail', params: { id: row.id } })">
          查看明细
        </ElButton>
        <ElButton
          v-if="row.status === 'DRAFT' && row.batch_session_id"
          link
          type="primary"
          @click="resumePackaging(asBatch(row))"
        >
          继续填写
        </ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
