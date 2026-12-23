<script setup lang="ts">
import { computed } from 'vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import type { SupplierDuePayableSummary } from '@/types/financeSupplierPayments';
import { ledgerMoney, optionLabel, partyKey } from '../../supplierLedgerDisplay';
import type { PaymentTableState } from '../use-payment-lists';

/** 到目标月份为止到期、还可以申请付款的货款，每家单位一行 */
const props = defineProps<{
  rows: SupplierDuePayableSummary[];
  state: PaymentTableState;
  filtered: boolean;
  canApply: boolean;
}>();
const emit = defineEmits<{ open: [party: string]; apply: [party: string]; clearFilters: [] }>();

const tableRows = computed(() => props.rows.map(row => ({ ...row, id: partyKey(row) })));
const actions = computed(() => [
  { key: 'open' as const, label: '查看明细' },
  ...(props.canApply ? [{ key: 'apply' as const, label: '申请付款' }] : [])
]);

function run(action: 'open' | 'apply', party: string) {
  if (action === 'apply') emit('apply', party);
  else emit('open', party);
}
</script>

<template>
  <ListTable
    v-bind="state"
    :rows="tableRows"
    aria-label="到期货款清单"
    @row-dblclick="(row: { id: string }) => emit('open', row.id)"
  >
    <ElTableColumn label="往来单位" min-width="220" fixed="left" show-overflow-tooltip>
      <template #default="{ row }">{{ optionLabel(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="以前月份到期可申请" min-width="160" align="right">
      <template #default="{ row }">{{ ledgerMoney(row.overdue_amount) }}</template>
    </ElTableColumn>
    <ElTableColumn label="本月到期可申请" min-width="148" align="right">
      <template #default="{ row }">{{ ledgerMoney(row.current_due_amount) }}</template>
    </ElTableColumn>
    <ElTableColumn label="到期可申请合计" min-width="148" align="right">
      <template #default="{ row }">{{ ledgerMoney(row.due_total) }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="180" fixed="right">
      <template #default="{ row }">
        <RowActions :label="`${row.supplier_name} 的操作`" :actions="actions" @select="run($event, row.id)" />
      </template>
    </ElTableColumn>
    <template #empty>
      <strong class="text-ink font-600">{{ filtered ? '没有匹配的到期货款' : '暂无到期可申请货款' }}</strong>
      <ElButton v-if="filtered" @click="emit('clearFilters')">清除筛选</ElButton>
    </template>
  </ListTable>
</template>
