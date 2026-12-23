<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { FinanceStatement } from '@/types/financeStatements';
import FactGrid from '../../shared/fact-grid.vue';
import { documentTag } from '../../shared/receipt/receipt-labels';
import { settlementTag } from '../statement-labels';

/** 对账单详情开头：单号、来源和当前余额 */
const props = defineProps<{ record: FinanceStatement }>();
const facts = computed(() => {
  const { record } = props;
  return [
    { label: '生产任务单', value: record.task_number },
    { label: '业务员', value: record.salesperson.name },
    { label: '结算类型', value: '人民币' },
    { label: '开始时间', value: record.task_order_date },
    { label: '结束时间', value: record.task_delivery_date },
    { label: '对账人员', value: record.operator.name },
    { label: '对账时间', value: formatDateTime(record.created_at) }
  ];
});
const balances = computed(() => {
  const { record } = props;
  return [
    { label: '已核销', value: `${record.settled_amount} 元` },
    { label: '有效折让', value: `${record.discount_amount} 元` },
    { label: '未付', value: `${record.outstanding_amount} 元` },
    { label: '可用订金', value: `${record.available_deposit_amount} 元` },
    { label: '累计银行到账', value: `${record.bank_received_amount} 元` }
  ];
});
</script>

<template>
  <header class="flex-y-center gap-12px">
    <h2 class="text-16px font-600">{{ record.number }}</h2>
    <StatusTag v-bind="documentTag(record.status)" />
    <StatusTag v-if="record.status === 'ACTIVE'" v-bind="settlementTag(record)" />
  </header>
  <ElAlert
    v-if="record.status === 'VOID'"
    :title="`已作废：${record.void_reason}；历史明细保留，占用已释放。`"
    type="info"
    :closable="false"
  />
  <ElAlert v-else-if="record.blocked_reason" :title="record.blocked_reason" type="info" :closable="false" />
  <FactGrid class="document-facts" :facts="facts" />
  <FactGrid class="bg-surface-subtle rounded-8px p-12px" :facts="balances" />
</template>
