<script setup lang="ts">
import { computed } from 'vue';
import type { RouteLocationRaw } from 'vue-router';
import { compactDecimal } from '@/utils/compactDecimal';
import { formatDateTime } from '@/utils/format';
import type { OutsourcePayableDetail } from '@/types/financeOutsourcePayables';
import FactGrid from '../../shared/fact-grid.vue';
import { outsourceTag, sourceLabel } from '../outsource-labels';

/** 外发应付明细的资料：应付本身，以及它的来源单 */
const props = defineProps<{ detail: OutsourcePayableDetail; has: (code: string) => boolean }>();
const emit = defineEmits<{ openRecord: [id: string]; openQuality: [] }>();

const canReadQuality = computed(
  () =>
    props.detail.source_kind === 'QUALITY' &&
    (props.has('outsourcing.view_outsourcingqualityreceipt') ||
      props.has('outsourcing.confirm_outsourcingqualityreceipt'))
);

const factoryLink = computed<RouteLocationRaw | null>(() => {
  const { confirmed_at: confirmedAt, factory_id: factoryId, business_month: month } = props.detail;
  if (!confirmedAt || !factoryId || !props.has('finance.view_supplierledger')) return null;
  return {
    name: 'finance-supplier-ledger',
    query: { month, factory_id: factoryId, detail: `factory:${factoryId}` }
  };
});

const orderLink = computed<RouteLocationRaw | null>(() => {
  const row = props.detail;
  const direct = row.source_kind === 'DIRECT';
  if (direct && props.has('outsourcing.manage_cutpieceprinting')) {
    return { name: 'cut-piece-printing-detail', params: { id: row.order_id } };
  }
  if (!props.has('outsourcing.view_outsourcingorder')) return null;
  return direct || row.source_snapshot.source_order_kind === 'PLAN'
    ? { name: 'workshop-outsourcing-tube-detail', params: { id: row.order_id } }
    : null;
});

const quantity = (value: string | null | undefined) => `${compactDecimal(value)} ${props.detail.unit}`;

const facts = computed(() => {
  const row = props.detail;
  const hasBalance = row.offset_amount !== null && row.remaining_amount !== null;
  return [
    { label: '生产任务单号', value: row.production_task_number },
    { label: '应付单号', value: row.number },
    { label: '状态', value: outsourceTag(row).label },
    { label: '加工厂', value: row.factory_name || '待核对', to: factoryLink.value },
    { label: '归属月份', value: row.business_month },
    { label: '应付金额', value: row.amount === null ? '待核价' : `${row.amount} 元` },
    ...(hasBalance
      ? [
          { label: '累计抵账', value: `${row.offset_amount} 元` },
          { label: '剩余可付', value: `${row.remaining_amount} 元` }
        ]
      : []),
    ...(row.adjustment_of_id
      ? [
          { label: '此前确认数量', value: quantity(row.prior_quantity) },
          { label: '此前确认金额', value: `${row.prior_amount} 元` }
        ]
      : []),
    ...(row.confirmed_at
      ? [
          { label: '财务确认人', value: row.confirmed_by_name },
          { label: '确认时间', value: formatDateTime(row.confirmed_at) },
          { label: '到期月份', value: row.due_month }
        ]
      : [])
  ];
});

const sourceFacts = computed(() => {
  const row = props.detail;
  const source = row.source_snapshot;
  const direct = row.source_kind === 'DIRECT';
  const quantities = direct
    ? [
        { label: '交接数量', value: quantity(source.dispatched_quantity) },
        { label: '接收车缝厂', value: source.receiver_factory_name },
        { label: '车缝单号', value: source.sewing_order_number }
      ]
    : [
        { label: '本次实收', value: quantity(source.received_quantity) },
        {
          label: '合格数 / 不良数',
          value: `${compactDecimal(source.accepted_quantity)} / ${quantity(source.defective_quantity)}`
        },
        { label: '检验人', value: source.checked_by_name },
        { label: '检验时间', value: formatDateTime(source.checked_at) }
      ];
  return [
    { label: direct ? '交接单号' : '回货单号', value: row.source_number },
    { label: direct ? '实际交接日期' : '回货日期', value: row.business_date },
    { label: '登记人', value: source.actor_name },
    { label: direct ? '原丝印单号' : '外发单号', value: row.order_number, to: orderLink.value },
    { label: '产品 / 部件', value: `${row.product_name} / ${row.part_name}` },
    { label: '工序', value: row.craft_name },
    ...quantities
  ];
});
</script>

<template>
  <FactGrid :facts="facts" />
  <ElButton
    v-if="detail.adjustment_of_id"
    class="self-start"
    link
    type="primary"
    @click="emit('openRecord', detail.adjustment_of_id)"
  >
    本单是差额调整，查看原应付
  </ElButton>
  <header class="flex-y-center gap-12px">
    <h3 class="text-14px font-600">{{ sourceLabel(detail) }}来源</h3>
    <ElButton v-if="canReadQuality" link type="primary" @click="emit('openQuality')">查看原质检</ElButton>
  </header>
  <FactGrid :facts="sourceFacts" />
</template>
