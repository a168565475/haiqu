<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { OutsourcePayable } from '@/types/financeOutsourcePayables';
import { outsourceTag, sourceLabel } from '../outsource-labels';

/** 外发业务单形成的应付 */
defineProps<{
  rows: OutsourcePayable[];
  total: number;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
  filtered: boolean;
}>();
const emit = defineEmits<{
  retry: [];
  'update:page': [page: number];
  'update:pageSize': [size: number];
  open: [id: string];
  clearFilters: [];
  showHistory: [];
}>();
</script>

<template>
  <ListTable
    :rows="rows"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :loading="loading"
    :error="error"
    error-title="外发应付加载失败"
    @retry="emit('retry')"
    @update:page="emit('update:page', $event)"
    @update:page-size="emit('update:pageSize', $event)"
    @row-dblclick="(row: OutsourcePayable) => emit('open', row.id)"
  >
    <ElTableColumn prop="production_task_number" label="生产任务单号" width="140" fixed="left" show-overflow-tooltip />
    <ElTableColumn label="加工厂" min-width="150" show-overflow-tooltip>
      <template #default="{ row }">{{ row.factory_name || '待核对' }}</template>
    </ElTableColumn>
    <ElTableColumn prop="craft_name" label="工序" width="96" show-overflow-tooltip />
    <ElTableColumn prop="part_name" label="部件" min-width="140" show-overflow-tooltip />
    <ElTableColumn label="来源" width="96">
      <template #default="{ row }">{{ sourceLabel(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="business_month" label="归属月份" width="96" />
    <ElTableColumn label="来源量 / 调整量" width="132" align="right">
      <template #default="{ row }">{{ compactDecimal(row.quantity) }} {{ row.unit }}</template>
    </ElTableColumn>
    <ElTableColumn label="参考单价" width="96" align="right">
      <template #default="{ row }">{{ compactDecimal(row.reference_unit_price) }}</template>
    </ElTableColumn>
    <ElTableColumn label="核定单价" width="96" align="right">
      <template #default="{ row }">{{ compactDecimal(row.unit_price) }}</template>
    </ElTableColumn>
    <ElTableColumn label="应付金额" width="112" align="right">
      <template #default="{ row }">{{ row.amount ?? '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="已付金额" width="106" align="right">
      <template #default="{ row }">{{ row.paid_amount ?? '0.00' }}</template>
    </ElTableColumn>
    <ElTableColumn label="剩余未付" width="106" align="right">
      <template #default="{ row }">{{ row.remaining_amount ?? row.amount ?? '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="108">
      <template #default="{ row }"><StatusTag v-bind="outsourceTag(row)" /></template>
    </ElTableColumn>
    <ElTableColumn prop="order_number" label="外发单号" min-width="140" show-overflow-tooltip />
    <ElTableColumn label="操作" width="100" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`${row.number} 的操作`"
          :actions="[{ key: 'open', label: '查看明细' }]"
          @select="emit('open', row.id)"
        />
      </template>
    </ElTableColumn>
    <template #empty>
      <strong class="text-ink font-600">{{ filtered ? '没有匹配的外发业务单' : '暂无外发业务单' }}</strong>
      <ElButton v-if="filtered" @click="emit('clearFilters')">清除筛选</ElButton>
      <ElButton v-else link type="primary" @click="emit('showHistory')">查看加工厂历史货款</ElButton>
    </template>
  </ListTable>
</template>
