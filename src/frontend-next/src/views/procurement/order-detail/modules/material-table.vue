<script setup lang="ts">
import { computed, h } from 'vue';
import type { PurchaseOrderReadDetail } from '@/types/purchaseOrderReadDetail';
import { formatMoney } from '../../purchaseOrderDetailDisplay';
import { orderedTotal, receiptTotal } from '../order-quantity';
import { currencyLabel, materialRows } from '../order-rows';

/** 材料明细和合计；打样单另列材质 */
const props = defineProps<{ order: PurchaseOrderReadDetail }>();

const rows = computed(() => materialRows(props.order));
const currency = computed(() => currencyLabel(props.order));
const totals = computed<Record<string, string>>(() => {
  const { lines, total_amount: amount } = props.order;
  return {
    index: '合计',
    purchase: orderedTotal(lines),
    amount: formatMoney(amount),
    received: receiptTotal(lines, 'received'),
    accepted: receiptTotal(lines, 'accepted'),
    returned: receiptTotal(lines, 'return')
  };
});

function summary({ columns }: { columns: Array<{ property?: string }> }) {
  return columns.map(({ property = '' }) => {
    const text = totals.value[property] ?? '';
    if (text !== '—' || property === 'amount') return text;
    return h('span', { title: '不同单位或缺少数量时不合计' }, text);
  });
}
</script>

<template>
  <ElTable
    :data="rows"
    row-key="id"
    data-testid="detail-table-materials"
    empty-text="暂无材料明细"
    :show-summary="rows.length > 0"
    :summary-method="summary"
  >
    <ElTableColumn prop="index" label="序号" width="64" />
    <ElTableColumn prop="name" label="物料名称" min-width="170" class-name="font-500" />
    <ElTableColumn prop="specification" label="规格" min-width="150" />
    <ElTableColumn v-if="order.source_type === 'SAMPLE'" prop="material" label="材质" min-width="90" />
    <ElTableColumn prop="color" label="颜色" min-width="96" />
    <ElTableColumn prop="purchase" label="采购数量" min-width="110" align="right" />
    <ElTableColumn prop="price" :label="`单价（${currency}）`" min-width="116" align="right" />
    <ElTableColumn prop="amount" :label="`金额（${currency}）`" min-width="116" align="right" class-name="font-500" />
    <ElTableColumn prop="received" label="累计到货" min-width="110" align="right" />
    <ElTableColumn prop="accepted" label="合格入库" min-width="110" align="right" />
    <ElTableColumn prop="returned" label="退货数量" min-width="110" align="right" />
  </ElTable>
</template>
