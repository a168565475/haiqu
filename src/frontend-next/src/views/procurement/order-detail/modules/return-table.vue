<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseOrderReadDetail } from '@/types/purchaseOrderReadDetail';
import { returnRows } from '../order-rows';
import { statusTone } from '../order-summary';
import TwoLineCell from './two-line-cell.vue';

/** 退货记录；打样单另列材质和颜色 */
const props = defineProps<{ order: PurchaseOrderReadDetail }>();
const rows = computed(() => returnRows(props.order));
</script>

<template>
  <ElTable :data="rows" row-key="id" data-testid="detail-table-returns" empty-text="暂无退货记录">
    <ElTableColumn label="退货单 / 来源入库单" width="190" fixed="left">
      <template #default="{ row }"><TwoLineCell :main="row.number || '—'" :sub="row.inbound || '—'" /></template>
    </ElTableColumn>
    <ElTableColumn label="物料 / 规格" min-width="170">
      <template #default="{ row }"><TwoLineCell :main="row.name" :sub="row.specification" /></template>
    </ElTableColumn>
    <ElTableColumn v-if="order.source_type === 'SAMPLE'" label="材质 / 颜色" min-width="100">
      <template #default="{ row }"><TwoLineCell :main="row.material" :sub="row.color" /></template>
    </ElTableColumn>
    <ElTableColumn prop="supplier" label="供应商" min-width="150" />
    <ElTableColumn prop="quantity" label="退货数量" min-width="110" align="right" />
    <ElTableColumn label="退货状态" width="120">
      <template #default="{ row }"><StatusTag :tone="statusTone(row.status)" :label="row.statusLabel" /></template>
    </ElTableColumn>
    <ElTableColumn prop="remark" label="品质说明" min-width="140" />
    <ElTableColumn prop="confirmedBy" label="采购确认人" width="104" />
    <ElTableColumn label="退货完成人 / 时间" width="150">
      <template #default="{ row }"><TwoLineCell :main="row.completedBy" :sub="row.completedAt" /></template>
    </ElTableColumn>
  </ElTable>
</template>
