<script setup lang="ts">
import type {
  ProductionSalesOrderSource,
  ProductionSalesOrderSourceBatch,
  ProductionSalesOrderSourceSummary
} from '@/types/productionTask';
import { money } from '../create-model';

/** 选销售订单和交付批次 */
const keyword = defineModel<string>('keyword', { required: true });
const batchId = defineModel<string>('batchId', { required: true });
defineProps<{
  rows: ProductionSalesOrderSourceSummary[];
  loading: boolean;
  order: ProductionSalesOrderSource | null;
  batches: ProductionSalesOrderSourceBatch[];
  batch: ProductionSalesOrderSourceBatch | null;
  selectedId: string;
  /** 从销售订单页带单进来时不能换单 */
  searchable: boolean;
  productText: (row: ProductionSalesOrderSourceSummary) => string;
  batchText: (row: ProductionSalesOrderSourceSummary) => string;
}>();
const emit = defineEmits<{ search: []; select: [orderId: string]; changeBatch: [] }>();
const asRow = (row: unknown) => row as ProductionSalesOrderSourceSummary;
</script>

<template>
  <div>
    <div v-if="searchable" class="flex gap-8px px-16px py-10px">
      <ElInput
        v-model="keyword"
        class="max-w-360px"
        clearable
        placeholder="搜索销售订单号"
        aria-label="搜索销售订单号"
        @keyup.enter="emit('search')"
        @clear="emit('search')"
      />
      <ElButton @click="emit('search')">查询</ElButton>
    </div>
    <ElTable
      v-loading="loading"
      :data="rows"
      row-key="id"
      max-height="260"
      highlight-current-row
      :current-row-key="selectedId"
      empty-text="没有可分配的销售订单"
      @row-click="emit('select', $event.id)"
    >
      <ElTableColumn width="44">
        <template #default="{ row }">
          <ElRadio
            :model-value="selectedId"
            :value="row.id"
            :aria-label="`选择销售订单 ${row.order_number}`"
            @change="emit('select', row.id)"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn prop="order_number" label="销售订单号" min-width="150" />
      <ElTableColumn label="产品" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">{{ productText(asRow(row)) }}</template>
      </ElTableColumn>
      <ElTableColumn label="交付批次" min-width="170">
        <template #default="{ row }">
          <ElSelect
            v-if="order?.id === row.id && batches.length > 1"
            v-model="batchId"
            aria-label="交付批次"
            @click.stop
            @change="emit('changeBatch')"
          >
            <ElOption v-for="item in batches" :key="item.id" :value="item.id" :label="item.batch_number" />
          </ElSelect>
          <span v-else>{{ batchText(asRow(row)) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="交期" width="120">
        <template #default="{ row }">
          {{ (order?.id === row.id ? batch?.planned_delivery_date : row.next_delivery_date) || '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="订单总额（人民币）" width="160" align="right">
        <template #default="{ row }">{{ money(row.total_amount_cny) }}</template>
      </ElTableColumn>
    </ElTable>
  </div>
</template>

<style scoped lang="scss">
// 单选列只要圆点
:deep(.el-radio__label) {
  display: none;
}
</style>
