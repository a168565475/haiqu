<script setup lang="ts">
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import type { SupplierPaymentApplicationRow } from '@/types/financeSupplierPayments';
import { ledgerMoney, optionLabel } from '../../supplierLedgerDisplay';
import type { PaymentTableState } from '../use-payment-lists';

/** 付款申请列表 */
defineProps<{ rows: SupplierPaymentApplicationRow[]; state: PaymentTableState; filtered: boolean }>();
const emit = defineEmits<{ open: [id: string]; clearFilters: [] }>();
</script>

<template>
  <ListTable
    v-bind="state"
    :rows="rows"
    aria-label="申请列表"
    @row-dblclick="(row: SupplierPaymentApplicationRow) => emit('open', row.id)"
  >
    <ElTableColumn label="申请单号" min-width="180" fixed="left">
      <template #default="{ row }">
        <ElButton link type="primary" @click="emit('open', row.id)">{{ row.number }}</ElButton>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="applied_on" label="申请日期" width="112" />
    <ElTableColumn label="往来单位" min-width="190" show-overflow-tooltip>
      <template #default="{ row }">{{ optionLabel(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="payee" label="收款抬头" min-width="180" show-overflow-tooltip />
    <ElTableColumn label="申请金额" width="124" align="right">
      <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
    </ElTableColumn>
    <ElTableColumn label="已付金额" width="124" align="right">
      <template #default="{ row }">{{ ledgerMoney(row.paid_amount) }}</template>
    </ElTableColumn>
    <ElTableColumn label="申请剩余金额" width="124" align="right">
      <template #default="{ row }">{{ ledgerMoney(row.remaining_amount) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="recorded_by_name" label="经办人" width="100" show-overflow-tooltip />
    <ElTableColumn label="操作" width="84" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`查看 ${row.number}`"
          :actions="[{ key: 'open', label: '查看' }]"
          @select="emit('open', row.id)"
        />
      </template>
    </ElTableColumn>
    <template #empty>
      <strong class="text-ink font-600">{{ filtered ? '没有匹配的付款申请' : '暂无付款申请' }}</strong>
      <ElButton v-if="filtered" @click="emit('clearFilters')">清除筛选</ElButton>
    </template>
  </ListTable>
</template>
