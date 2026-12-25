<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { downloadSupplierPurchaseSheetXlsx } from '@/api/purchaseOrders';
import { downloadBlob } from '@/utils/download';
import { formatDate } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { TaskOrderSupplier } from '@/types/taskOrder';
import { formatScaled, scaledProduct } from '../../purchaseAmounts';
import { apiErrorMessage } from '../../order-form/order-form-error';

/** 已下单：每家供应商一行，各有自己的采购表 */
defineProps<{ rows: TaskOrderSupplier[]; canRead: boolean }>();
const router = useRouter();
const downloading = ref('');
const asRow = (row: unknown) => row as TaskOrderSupplier;

function amount(row: TaskOrderSupplier) {
  const total = scaledProduct(row.total_amount ?? '', '1');
  return total === null ? '—' : `¥${formatScaled(total)}`;
}

function arrival(row: TaskOrderSupplier) {
  if (row.sheet_status === 'DRAFT') return { tone: 'waiting', label: '采购表还没发布' } as const;
  if (row.waiting_line_count) return { tone: 'active', label: `还有 ${row.waiting_line_count} 项没到` } as const;
  return { tone: 'done', label: '已到齐' } as const;
}

const openSheet = (row: TaskOrderSupplier) =>
  router.push(
    row.sheet_id
      ? { name: 'supplier-purchase-sheet-editor', params: { id: row.sheet_id } }
      : { name: 'supplier-purchase-sheets', query: { purchase_order_id: row.purchase_order_id } }
  );

async function download(row: TaskOrderSupplier) {
  downloading.value = row.sheet_id!;
  try {
    downloadBlob(
      await downloadSupplierPurchaseSheetXlsx(row.sheet_id!),
      `${row.supplier_name}_${row.order_number}.xlsx`
    );
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '导出失败，请重试。'));
  } finally {
    downloading.value = '';
  }
}
</script>

<template>
  <ElTable :data="rows" :row-key="row => `${row.purchase_order_id}:${row.supplier_id}`" data-testid="ordered-suppliers">
    <ElTableColumn label="供应商" min-width="180" show-overflow-tooltip>
      <template #default="{ row }">
        <strong class="font-600">{{ row.supplier_name || '—' }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="line_count" label="物料" width="80" align="right" />
    <ElTableColumn label="金额" width="136" align="right">
      <template #default="{ row }">
        <span class="tabular-nums">{{ amount(asRow(row)) }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="下单" width="116">
      <template #default="{ row }">{{ formatDate(row.ordered_at) }}</template>
    </ElTableColumn>
    <ElTableColumn label="交期" width="116">
      <template #default="{ row }">{{ formatDate(row.delivery_date) }}</template>
    </ElTableColumn>
    <ElTableColumn label="到货" min-width="150">
      <template #default="{ row }">
        <RouterLink
          class="arrival-link"
          title="查看到货明细"
          :to="{ name: 'purchase-order-detail', params: { id: row.purchase_order_id } }"
        >
          <StatusTag v-bind="arrival(asRow(row))" />
        </RouterLink>
      </template>
    </ElTableColumn>
    <ElTableColumn width="190" align="right" fixed="right">
      <template #default="{ row }">
        <template v-if="canRead">
          <ElButton link type="primary" @click="openSheet(asRow(row))">供应商采购表</ElButton>
          <ElButton
            v-if="row.sheet_status === 'PUBLISHED'"
            link
            type="primary"
            :loading="downloading === row.sheet_id"
            @click="download(asRow(row))"
          >
            导出
          </ElButton>
        </template>
      </template>
    </ElTableColumn>
    <template #empty>
      <span class="block py-28px">还没下过单。上面填好后按“下单”，这里会按供应商列出来。</span>
    </template>
  </ElTable>
</template>

<style scoped>
.arrival-link:hover {
  opacity: 0.8;
}
</style>
