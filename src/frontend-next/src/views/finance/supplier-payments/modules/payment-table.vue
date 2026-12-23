<script setup lang="ts">
import ListTable from '@/components/list/list-table.vue';
import type { SupplierPaymentRecord } from '@/types/financeSupplierPayments';
import { ledgerMoney, optionLabel } from '../../supplierLedgerDisplay';
import type { PaymentTableState } from '../use-payment-lists';

/** 实际付款记录；已更正的单号划掉 */
defineProps<{ rows: SupplierPaymentRecord[]; state: PaymentTableState; filtered: boolean }>();
const emit = defineEmits<{ open: [id: string]; clearFilters: [] }>();

const isVoid = (row: SupplierPaymentRecord) => row.status === 'VOID';
</script>

<template>
  <ListTable
    v-bind="state"
    :rows="rows"
    aria-label="实付列表"
    @row-dblclick="(row: SupplierPaymentRecord) => emit('open', row.id)"
  >
    <ElTableColumn label="付款单号" min-width="180" fixed="left">
      <template #default="{ row }">
        <ElButton
          link
          type="primary"
          :class="{ 'line-through': isVoid(row) }"
          :aria-label="isVoid(row) ? `${row.number} 已更正` : undefined"
          :title="isVoid(row) ? '已更正' : undefined"
          @click="emit('open', row.id)"
        >
          {{ row.number }}
        </ElButton>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="business_date" label="付款日期" width="112" />
    <ElTableColumn label="往来单位" min-width="190" show-overflow-tooltip>
      <template #default="{ row }">{{ optionLabel(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="payee" label="收款人" min-width="180" show-overflow-tooltip />
    <ElTableColumn prop="account_name" label="付款账户" min-width="190" show-overflow-tooltip />
    <ElTableColumn label="实付金额" width="124" align="right">
      <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="recorded_by_name" label="经办人" width="100" show-overflow-tooltip />
    <template #empty>
      <strong class="text-ink font-600">{{ filtered ? '没有匹配的付款记录' : '暂无付款记录' }}</strong>
      <ElButton v-if="filtered" @click="emit('clearFilters')">清除筛选</ElButton>
    </template>
  </ListTable>
</template>
