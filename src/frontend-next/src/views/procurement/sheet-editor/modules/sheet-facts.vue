<script setup lang="ts">
import { computed } from 'vue';
import { formatPurchaseSheetNumber } from '@/utils/purchaseSheetLineDisplay';
import FactList from '@/components/page/fact-list.vue';
import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';

const props = defineProps<{ sheet: SupplierPurchaseSheet }>();

const facts = computed(() => {
  const content = props.sheet.content_snapshot;
  return [
    { label: '甲方', value: content.buyer.name },
    { label: '乙方', value: content.seller.name },
    { label: '合同模板', value: props.sheet.template_name },
    ...(content.order.source_type === 'SAMPLE' ? [] : [{ label: '销售订单', value: content.order.sales_order_number }]),
    {
      label: '结算方式',
      value: content.settlement_mode === 'ACTUAL_WEIGHT' ? '按实际重量结算' : '按数量和单价结算'
    },
    { label: '税率', value: content.tax_rate ? `${formatPurchaseSheetNumber(content.tax_rate)}%` : '' },
    { label: '运费', value: content.freight_bearer ? `${content.freight_bearer}承担` : '' }
  ];
});
</script>

<template>
  <FactList :facts="facts" />
</template>
