<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { BomProductionTaskProduct } from '@/types/bom';
import { productCode, productColor, taskStatus, unitName } from '../task-products';

defineProps<{ rows: BomProductionTaskProduct[]; loading: boolean }>();
const emit = defineEmits<{ select: [item: BomProductionTaskProduct] }>();

const asProduct = (row: unknown) => row as BomProductionTaskProduct;
</script>

<template>
  <ElTable
    v-loading="loading"
    :data="rows"
    row-key="id"
    height="100%"
    class="task-table"
    @row-click="emit('select', asProduct($event))"
  >
    <ElTableColumn prop="task_number" label="生产任务单" min-width="140" show-overflow-tooltip />
    <ElTableColumn label="产品名称" min-width="200">
      <template #default="{ row }">
        <TitleCell :title="row.product_name" :note="productCode(asProduct(row))" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="220" show-overflow-tooltip>
      <template #default="{ row }">{{ productColor(asProduct(row)) || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="生产数量" width="130" align="right">
      <template #default="{ row }">{{ formatQuantity(row.order_quantity, unitName(asProduct(row))) }}</template>
    </ElTableColumn>
    <ElTableColumn label="任务状态" width="120">
      <template #default="{ row }"><StatusTag v-bind="taskStatus(asProduct(row))" /></template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="84" align="center">
      <template #default="{ row }">
        <ElButton link type="primary" @click.stop="emit('select', asProduct(row))">选择</ElButton>
      </template>
    </ElTableColumn>
    <template #empty>{{ loading ? ' ' : '没有可建立 BOM 的生产任务单' }}</template>
  </ElTable>
</template>

<style scoped lang="scss">
.task-table :deep(.el-table__row) {
  cursor: pointer;
}
</style>
