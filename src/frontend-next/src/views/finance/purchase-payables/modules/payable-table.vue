<script setup lang="ts">
import { computed } from 'vue';
import type { TableColumnCtx } from 'element-plus';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchasePayableListLine, PurchasePayableStatus } from '@/types/financePurchasePayables';
import {
  inboundDates,
  listPayableAmount,
  listQuantityColumns,
  listQuantityText,
  listReferencePrice,
  payableTag,
  rowsForPayableLine
} from '../payable-display';
import type { PayableTableRow } from '../payable-display';
import MaterialSpecification from './material-specification.vue';

/** 仓库收货形成的应付明细，可勾选多行一起核价 */
const props = defineProps<{
  rows: PurchasePayableListLine[];
  total: number;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
  status: PurchasePayableStatus;
  filtered: boolean;
}>();
const emit = defineEmits<{
  retry: [];
  'update:page': [page: number];
  'update:pageSize': [size: number];
  open: [rows: PayableTableRow[]];
  clearFilters: [];
}>();
const selectedIds = defineModel<string[]>('selected', { required: true });

const tableRows = computed(() => props.rows.flatMap(row => rowsForPayableLine(row)));
const allSelected = computed(() => selectedIds.value.length > 0 && selectedIds.value.length === tableRows.value.length);
const partSelected = computed(() => selectedIds.value.length > 0 && !allSelected.value);
const containsPackages = computed(() => props.rows.some(row => row.package_summary));
const hasSettlementMonth = computed(() => props.rows.some(row => row.package));
const showsPayments = computed(() => ['WAITING_PAYMENT', 'PARTIALLY_PAID', 'PAID'].includes(props.status));
const openLabel = computed(
  () => ({ WAITING_PRICE: '核价', WAITING_FINANCE_CONFIRM: '确认' })[props.status as string] ?? '详情'
);

function toggle(row: PayableTableRow) {
  selectedIds.value = selectedIds.value.includes(row.id)
    ? selectedIds.value.filter(id => id !== row.id)
    : [...selectedIds.value, row.id];
}

function toggleAll(checked: boolean) {
  selectedIds.value = checked ? tableRows.value.map(row => row.id) : [];
}

/** 点行内任意位置都能勾选；复选框和操作按钮自己处理点击 */
function rowClicked(row: PayableTableRow, column: TableColumnCtx<PayableTableRow>) {
  if (!props.loading && !['select', 'operation'].includes(column.columnKey)) toggle(row);
}

function openSelected() {
  const ids = new Set(selectedIds.value);
  const chosen = tableRows.value.filter(row => ids.has(row.id));
  if (!chosen.length) return;
  selectedIds.value = [];
  emit('open', chosen);
}

defineExpose({ openSelected });
</script>

<template>
  <ListTable
    class="payable-table"
    :rows="tableRows"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :loading="loading"
    :error="error"
    error-title="采购应付加载失败"
    @retry="emit('retry')"
    @update:page="emit('update:page', $event)"
    @update:page-size="emit('update:pageSize', $event)"
    @row-click="rowClicked"
  >
    <ElTableColumn column-key="select" width="52" align="center" fixed="left">
      <template #header>
        <ElCheckbox
          aria-label="全选本页"
          :model-value="allSelected"
          :indeterminate="partSelected"
          :disabled="!tableRows.length"
          @change="toggleAll(Boolean($event))"
        />
      </template>
      <template #default="{ row }">
        <ElCheckbox
          :aria-label="`选择${row.displayName}`"
          :model-value="selectedIds.includes(row.id)"
          @change="toggle(row)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn prop="production_task_number" label="生产任务单号" width="134" fixed="left" show-overflow-tooltip />
    <ElTableColumn label="入库日期" width="110" show-overflow-tooltip>
      <template #default="{ row }">{{ inboundDates(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="displayName" label="物料信息" min-width="170" show-overflow-tooltip />
    <ElTableColumn label="规格" min-width="190">
      <template #default="{ row }"><MaterialSpecification :row="row" /></template>
    </ElTableColumn>
    <ElTableColumn prop="displayColor" label="颜色" width="92" show-overflow-tooltip />
    <ElTableColumn label="订单数量" width="108" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ listQuantityText(row, 'order_quantity') }}</template>
    </ElTableColumn>
    <ElTableColumn
      v-for="column in listQuantityColumns"
      :key="column.field"
      :label="column.label"
      width="102"
      align="right"
      show-overflow-tooltip
    >
      <template #default="{ row }">{{ listQuantityText(row, column.field) }}</template>
    </ElTableColumn>
    <ElTableColumn label="采购参考单价" :width="containsPackages ? 170 : 124" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ listReferencePrice(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="应付金额" width="118" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ listPayableAmount(row) }}</template>
    </ElTableColumn>
    <template v-if="showsPayments">
      <ElTableColumn label="已付金额" width="106" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ row.paid_amount ?? '0.00' }}</template>
      </ElTableColumn>
      <ElTableColumn label="剩余未付" width="106" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ row.remaining_amount ?? '—' }}</template>
      </ElTableColumn>
    </template>
    <ElTableColumn label="应付状态" width="108">
      <template #default="{ row }"><StatusTag v-bind="payableTag(row)" /></template>
    </ElTableColumn>
    <ElTableColumn prop="supplier_name" label="供应商" min-width="150" show-overflow-tooltip />
    <ElTableColumn v-if="hasSettlementMonth" label="货款归属月份" width="116">
      <template #default="{ row }">{{ row.package?.settlement_month ?? '—' }}</template>
    </ElTableColumn>
    <ElTableColumn column-key="operation" label="操作" width="84" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`选择${row.displayName}的操作`"
          :actions="[{ key: 'open', label: openLabel }]"
          @select="emit('open', [row])"
        />
      </template>
    </ElTableColumn>
    <template #empty>
      <strong class="text-ink font-600">{{ filtered ? '没有匹配的采购应付明细' : '暂无采购应付明细' }}</strong>
      <ElButton v-if="filtered" @click="emit('clearFilters')">清除筛选</ElButton>
    </template>
  </ListTable>
</template>
