<script setup lang="ts">
import { productionSalesOrderSourceImageUrl } from '@/api/productionTasks';
import TitleCell from '@/components/list/title-cell.vue';
import ProductImage from '@/components/products/ProductImage.vue';
import type { ProductionSalesOrderSourceLine } from '@/types/productionTask';
import type { SalesOrderBatchLine } from '@/types/salesOrder';
import { formatQuantity, money } from '../create-model';
import type { ColorProductionLine } from '../create-model';

/** 批次带出的产品，只填本次数量 */
const props = defineProps<{
  orderId: string;
  lines: ColorProductionLine[];
  sourceLine: (line: ColorProductionLine) => SalesOrderBatchLine | undefined;
  orderLine: (line: ColorProductionLine) => ProductionSalesOrderSourceLine | undefined;
  name: (line: ColorProductionLine) => string;
  description: (line: ColorProductionLine) => string;
  amount: (line: ColorProductionLine) => string | null;
  unitName: (line: ColorProductionLine) => string;
}>();
const asLine = (row: unknown) => row as ColorProductionLine;

function imageUrl(line: ColorProductionLine) {
  const source = props.orderLine(line);
  return source?.product_image_id ? productionSalesOrderSourceImageUrl(props.orderId, source.id) : '';
}
const maxQuantity = (line: ColorProductionLine) => Math.floor(Number(props.sourceLine(line)?.remaining_quantity || 0));
</script>

<template>
  <ElTable :data="lines" row-key="key" empty-text="该来源没有可分配产品">
    <ElTableColumn label="图片" width="68">
      <template #default="{ row }"><ProductImage :src="imageUrl(asLine(row))" :name="name(asLine(row))" /></template>
    </ElTableColumn>
    <ElTableColumn label="产品" min-width="220">
      <template #default="{ row }">
        <TitleCell :title="name(asLine(row))" :note="description(asLine(row))" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="可分配" width="130" align="right">
      <template #default="{ row }">
        {{ formatQuantity(sourceLine(asLine(row))?.remaining_quantity || 0) }} {{ unitName(asLine(row)) }}
      </template>
    </ElTableColumn>
    <ElTableColumn label="本次生产量" width="150" align="right">
      <template #default="{ row }">
        <ElInputNumber
          v-model="row.quantity"
          class="w-full!"
          :min="1"
          :max="maxQuantity(asLine(row))"
          :precision="0"
          :controls="false"
          :aria-label="`${name(asLine(row))}本次生产量`"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="人民币单价" width="120" align="right">
      <template #default="{ row }">{{ money(orderLine(asLine(row))?.unit_price_cny) }}</template>
    </ElTableColumn>
    <ElTableColumn label="订单行金额" width="130" align="right">
      <template #default="{ row }">{{ money(orderLine(asLine(row))?.line_total_cny) }}</template>
    </ElTableColumn>
    <ElTableColumn label="本次金额" width="130" align="right">
      <template #default="{ row }">
        {{ money(amount(asLine(row))) }}
      </template>
    </ElTableColumn>
  </ElTable>
</template>
