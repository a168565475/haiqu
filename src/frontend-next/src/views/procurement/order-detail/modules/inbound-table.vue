<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseOrderReadDetail } from '@/types/purchaseOrderReadDetail';
import { inboundRows } from '../order-rows';
import { statusTone } from '../order-summary';
import TwoLineCell from './two-line-cell.vue';

/** 入库记录；打样单另列材质和颜色 */
const props = defineProps<{ order: PurchaseOrderReadDetail }>();
const rows = computed(() => inboundRows(props.order));
</script>

<template>
  <ElTable :data="rows" row-key="id" data-testid="detail-table-inbounds" empty-text="暂无入库记录">
    <ElTableColumn label="入库单 / 日期" width="176" fixed="left">
      <template #default="{ row }"><TwoLineCell :main="row.number || '—'" :sub="row.date || '—'" /></template>
    </ElTableColumn>
    <ElTableColumn label="物料 / 规格" min-width="170">
      <template #default="{ row }"><TwoLineCell :main="row.name" :sub="row.specification" /></template>
    </ElTableColumn>
    <ElTableColumn v-if="order.source_type === 'SAMPLE'" label="材质 / 颜色" min-width="100">
      <template #default="{ row }"><TwoLineCell :main="row.material" :sub="row.color" /></template>
    </ElTableColumn>
    <ElTableColumn prop="supplier" label="供应商" min-width="140" />
    <ElTableColumn prop="received" label="到货数量" min-width="104" align="right" />
    <ElTableColumn prop="accepted" label="合格入库" min-width="104" align="right" />
    <ElTableColumn prop="returned" label="退货数量" min-width="104" align="right" />
    <ElTableColumn label="入库状态" width="108">
      <template #default="{ row }"><StatusTag :tone="statusTone(row.status)" :label="row.statusLabel" /></template>
    </ElTableColumn>
    <ElTableColumn prop="warehouse" label="仓库位置" min-width="130" />
    <ElTableColumn prop="receiver" label="收货人" width="88" />
    <ElTableColumn label="品质确认人 / 时间" width="150">
      <template #default="{ row }"><TwoLineCell :main="row.inspector" :sub="row.inspectedAt" /></template>
    </ElTableColumn>
    <ElTableColumn prop="remark" label="品质说明" min-width="130" />
  </ElTable>
</template>
