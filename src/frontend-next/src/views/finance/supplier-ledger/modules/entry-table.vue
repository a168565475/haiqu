<script setup lang="ts">
import { computed } from 'vue';
import type { RouteLocationRaw } from 'vue-router';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { SupplierLedgerEntry, SupplierLedgerEntryPage } from '@/types/financeSupplierLedger';
import { ledgerMoney, payableRoute } from '../../supplierLedgerDisplay';
import EntryLink from './entry-link.vue';

/** 一家单位当月的逐笔应付、付款、抵账和调账；加工厂与材料商的来源列不同 */
const props = defineProps<{
  result?: SupplierLedgerEntryPage;
  factory: boolean;
  canViewOutsource: boolean;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
}>();
const emit = defineEmits<{
  retry: [];
  'update:page': [page: number];
  'update:pageSize': [size: number];
  openSettlement: [row: SupplierLedgerEntry];
  openInbound: [id: string];
}>();

// 应付、付款、抵账可能同号，行号要带上种类
const rows = computed(() => (props.result?.data ?? []).map(row => ({ ...row, id: `${row.entry_kind}${row.id}` })));

const statusTag = (row: SupplierLedgerEntry) => ({
  label: row.status_display,
  tone: row.status === 'ACTIVE' || row.confirmed_date ? ('done' as const) : ('waiting' as const)
});

function outsourceRoute(row: SupplierLedgerEntry, kind: SupplierLedgerEntry['entry_kind']) {
  if (row.entry_kind !== kind || !row.outsource_payable_id || !props.canViewOutsource) return null;
  return payableRoute('OUTSOURCE', row.outsource_payable_id);
}

function numberRoute(row: SupplierLedgerEntry): RouteLocationRaw | null {
  if (row.manual_id) return payableRoute('MANUAL', row.manual_id);
  const outsource = outsourceRoute(row, 'OUTSOURCE');
  if (outsource) return outsource;
  return row.payable_id ? payableRoute('PURCHASE', row.payable_id) : null;
}

const orderRoute = (row: SupplierLedgerEntry) =>
  row.purchase_order_id ? { name: 'purchase-order-detail', params: { id: row.purchase_order_id } } : null;
const taskRoute = (row: SupplierLedgerEntry) =>
  row.production_task_id ? { name: 'production-task-detail', params: { taskId: row.production_task_id } } : null;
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
    aria-label="当月逐笔明细"
    @retry="emit('retry')"
    @update:page="emit('update:page', $event)"
    @update:page-size="emit('update:pageSize', $event)"
  >
    <ElTableColumn v-if="factory" label="生产任务单号" width="150" fixed="left">
      <template #default="{ row }">
        <EntryLink :to="taskRoute(row)" :text="row.production_task_number" />
      </template>
    </ElTableColumn>
    <ElTableColumn prop="business_date" label="业务日期" width="110" />
    <ElTableColumn prop="type_display" label="类型" width="110" show-overflow-tooltip />
    <ElTableColumn label="状态" width="108">
      <template #default="{ row }"><StatusTag v-bind="statusTag(row)" /></template>
    </ElTableColumn>
    <ElTableColumn label="业务单号" width="180">
      <template #default="{ row }">
        <EntryLink
          :to="numberRoute(row)"
          :text="row.number"
          :openable="Boolean(row.document_id)"
          @open="emit('openSettlement', row)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="原单号／对应单号" min-width="145" show-overflow-tooltip>
      <template #default="{ row }">
        <EntryLink :to="outsourceRoute(row, 'OFFSET')" :text="row.source_number" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="本笔应付" width="112" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
    </ElTableColumn>
    <ElTableColumn label="本笔实付" width="112" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ ledgerMoney(row.paid_amount) }}</template>
    </ElTableColumn>
    <ElTableColumn label="本笔抵账" width="112" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ ledgerMoney(row.offset_amount) }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="!factory" label="入库日期" width="110">
      <template #default="{ row }">{{ row.inbound_date ?? '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="财务确认日期" width="116">
      <template #default="{ row }">
        <span :title="row.confirmed_by">{{ row.confirmed_date || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="factory" prop="order_number" label="外发单号" width="160" show-overflow-tooltip />
    <template v-else>
      <ElTableColumn label="采购单号" width="170">
        <template #default="{ row }">
          <EntryLink :to="orderRoute(row)" :text="row.purchase_order_number" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="入库单号" width="170">
        <template #default="{ row }">
          <EntryLink
            :text="row.inbound_number"
            :openable="Boolean(row.inbound_id)"
            @open="emit('openInbound', row.inbound_id)"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="生产单号" width="150">
        <template #default="{ row }">
          <EntryLink :to="taskRoute(row)" :text="row.production_task_number" />
        </template>
      </ElTableColumn>
    </template>
    <ElTableColumn :label="factory ? '项目／部件' : '材料名称'" width="160" show-overflow-tooltip>
      <template #default="{ row }">{{ row.material || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="规格" width="190" show-overflow-tooltip>
      <template #default="{ row }">{{ row.specification || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="结算数量" width="112" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ row.quantity ?? '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="计价单位" width="84" show-overflow-tooltip>
      <template #default="{ row }">{{ row.unit || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="核定单价" width="112" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ row.unit_price ?? '—' }}</template>
    </ElTableColumn>
    <template #empty>
      <strong class="text-ink font-600">当月暂无逐笔记录</strong>
    </template>
  </ListTable>
</template>
