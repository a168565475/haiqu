<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import CellLink from '@/components/list/cell-link.vue';
import ListTable from '@/components/list/list-table.vue';
import type { SupplierLedgerSummary, SupplierLedgerSummaryPage } from '@/types/financeSupplierLedger';
import { ledgerMoney, optionLabel, partyKey } from '../../supplierLedgerDisplay';

/** 每家往来单位一行的月度汇总，点名称看当月逐笔 */
const props = defineProps<{
  result?: SupplierLedgerSummaryPage;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
  filtered: boolean;
}>();
const emit = defineEmits<{
  retry: [];
  'update:page': [page: number];
  'update:pageSize': [size: number];
  open: [party: string];
  clearFilters: [];
}>();

const route = useRoute();
const columns: Array<{ field: keyof SupplierLedgerSummary; label: string; width: number }> = [
  { field: 'opening_amount', label: '期初未付', width: 116 },
  { field: 'current_amount', label: '本月应付', width: 116 },
  { field: 'paid_amount', label: '本月实付', width: 116 },
  { field: 'offset_amount', label: '本月抵账', width: 116 },
  { field: 'closing_amount', label: '期末未付', width: 116 },
  { field: 'unused_prepayment', label: '未抵预付款', width: 116 },
  { field: 'invoiced_amount', label: '本月开票', width: 116 },
  { field: 'pending_invoice_amount', label: '截止目前欠票', width: 124 }
];
const rows = computed(() => (props.result?.data ?? []).map(row => ({ ...row, id: partyKey(row) })));
const detailRoute = (party: string) => ({
  name: 'finance-supplier-ledger',
  query: { ...route.query, detail: party }
});
</script>

<template>
  <ListTable
    :rows="rows"
    :total="result?.meta.total ?? 0"
    :page="page"
    :page-size="pageSize"
    :loading="loading"
    :error="error"
    error-title="供应商往来明细加载失败"
    aria-label="供应商月度汇总"
    @retry="emit('retry')"
    @update:page="emit('update:page', $event)"
    @update:page-size="emit('update:pageSize', $event)"
    @row-dblclick="(row: { id: string }) => emit('open', row.id)"
  >
    <ElTableColumn label="往来单位" min-width="230" fixed="left">
      <template #default="{ row }">
        <CellLink :to="detailRoute(row.id)" :text="optionLabel(row)" />
      </template>
    </ElTableColumn>
    <ElTableColumn
      v-for="column in columns"
      :key="column.field"
      :label="column.label"
      :min-width="column.width"
      align="right"
      show-overflow-tooltip
    >
      <template #default="{ row }">{{ ledgerMoney(row[column.field]) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="pending_count" label="待核价笔数" width="104" align="right" />
    <template #empty>
      <strong class="text-ink font-600">{{ filtered ? '没有匹配的往来单位' : '暂无往来记录' }}</strong>
      <ElButton v-if="filtered" @click="emit('clearFilters')">清除筛选</ElButton>
    </template>
  </ListTable>
</template>
