<script setup lang="ts">
import { PAGE_SIZES } from '@/hooks/use-list-page';
import { formatQuantity } from '@/utils/format';
import { unifiedProductAttribute } from '@/utils/unifiedOutsourcingDisplay';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { OutsourcingQuantitySummary, UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing';
import { outsourcingStatusTag } from '../../outsourcing-labels';

/** 这家加工厂经手的外发单；发出和回货只算本厂，单位可能不同，所以分别列出、不计算差额 */
defineProps<{
  rows: UnifiedOutsourcingOrder[];
  total: number;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
}>();
const emit = defineEmits<{ retry: []; open: [row: UnifiedOutsourcingOrder]; page: [page: number, size: number] }>();

const quantities = (items: OutsourcingQuantitySummary[], empty: string) =>
  items.map(item => formatQuantity(item.quantity, item.unit)).join('、') || empty;

function productName(row: UnifiedOutsourcingOrder) {
  const name = row.product.product_name || '—';
  return row.product_count > 1 ? `${name} 等 ${row.product_count} 款` : name;
}
</script>

<template>
  <ElAlert v-if="error" :title="error" type="error" :closable="false">
    <ElButton link type="primary" @click="emit('retry')">重试</ElButton>
  </ElAlert>
  <template v-else>
    <ElTable v-loading="loading" :data="rows" row-key="row_key" empty-text="暂无关联外发单">
      <ElTableColumn label="外发单号 / 排产计划号" width="208">
        <template #default="{ row }"><TitleCell :title="row.order_number" :note="row.schedule_number" /></template>
      </ElTableColumn>
      <ElTableColumn label="产品名称" min-width="176">
        <template #default="{ row }">
          <TitleCell :title="productName(row)" :note="row.product.item_number || row.product.product_number || '—'" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ unifiedProductAttribute(row, 'color_name') }}</template>
      </ElTableColumn>
      <ElTableColumn prop="source_label" label="材料来源" width="120" show-overflow-tooltip />
      <ElTableColumn label="本厂发出数量" width="128" align="right">
        <template #default="{ row }">{{ quantities(row.dispatched_quantities, '未发出') }}</template>
      </ElTableColumn>
      <ElTableColumn label="本厂合格回货" width="128" align="right">
        <template #default="{ row }">{{ quantities(row.returned_quantities, '未回货') }}</template>
      </ElTableColumn>
      <ElTableColumn label="交货日期" width="112">
        <template #default="{ row }">{{ row.delivery_date || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="96">
        <template #default="{ row }"><StatusTag v-bind="outsourcingStatusTag(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="88" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" @click="emit('open', row)">查看详情</ElButton>
        </template>
      </ElTableColumn>
    </ElTable>
    <footer class="h-44px flex-y-center justify-end px-16px">
      <ElPagination
        :current-page="page"
        :page-size="pageSize"
        :total="total"
        :page-sizes="PAGE_SIZES"
        layout="sizes, prev, pager, next"
        @update:current-page="emit('page', $event, pageSize)"
        @update:page-size="emit('page', 1, $event)"
      />
    </footer>
  </template>
</template>
