<script setup lang="ts">
import { computed, ref } from 'vue';
import { getSewingItems } from '@/api/sewingOutsourcingWorkbench';
import type { SewingQuantityLine, SewingQueue } from '@/types/sewingOutsourcingWorkbench';
import DialogShell from '../../components/items-dialog.vue';
import { useRequest } from '../../components/use-request';
import { orderLineRows } from '../order-lines';
import type { OrderLineRow } from '../order-lines';

/** 外协单清单：同一张总单的几个部位（材料）合并单号 */
const props = defineProps<{ category: SewingQueue; title: string; asOf: string; date?: string }>();
const emit = defineEmits<{ close: [] }>();
const page = ref(1);
const { data, error, retry } = useRequest(
  [() => props.category, () => props.date, page],
  signal => getSewingItems(props.category, page.value, props.date, signal),
  '加载外协单明细'
);

const sending = computed(() => ['send', 'late_send', 'today_send', 'partial'].includes(props.category));
const rows = computed(() => orderLineRows(data.value?.data ?? [], sending.value, props.asOf));

/** 单号、日期等整单共用的列合并成一格 */
function mergeOrder({ row, column }: { row: OrderLineRow; column: { columnKey?: string } }) {
  const merged = column.columnKey === 'order' || (column.columnKey === 'due' && sending.value);
  return { rowspan: merged ? row.span : 1, colspan: merged && !row.span ? 0 : 1 };
}

const amount = (line: SewingQuantityLine | null, field: 'target' | 'actual' | 'remaining') =>
  line ? `${line[field]} ${line.unit}` : '—';
const lastDate = ({ order }: OrderLineRow) =>
  (sending.value ? order.last_dispatch_date : order.last_receipt_date) || '尚无记录';
</script>

<template>
  <DialogShell
    v-model:page="page"
    :title="title"
    :width="1160"
    :loading="!data"
    :error="error"
    :empty-text="rows.length ? '' : '当前没有这类外协单。'"
    :total="data?.meta.total ?? 0"
    unit="张总单"
    :page-size="20"
    @retry="retry"
    @close="emit('close')"
  >
    <ElTable :data="rows" row-key="key" max-height="540" :span-method="mergeOrder">
      <ElTableColumn column-key="order" label="生产任务单号" min-width="130">
        <template #default="{ row }">
          <RouterLink
            class="item-link"
            :to="{ name: 'workshop-outsourcing-tube-detail', params: { id: row.order.id } }"
          >
            {{ row.order.task_number }}
          </RouterLink>
        </template>
      </ElTableColumn>
      <ElTableColumn column-key="order" label="产品" min-width="120">
        <template #default="{ row }">{{ row.order.product_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn column-key="order" label="外协单号" min-width="120">
        <template #default="{ row }">{{ row.order.order_number }}</template>
      </ElTableColumn>
      <ElTableColumn label="加工厂" min-width="100">
        <template #default="{ row }">
          {{ row.line?.factory_name || row.order.factories.join('、') || '待核对' }}
        </template>
      </ElTableColumn>
      <ElTableColumn :label="sending ? '投入材料' : '应回部位'" min-width="110">
        <template #default="{ row }">{{ row.line?.name || '待核对' }}</template>
      </ElTableColumn>
      <ElTableColumn column-key="due" :label="sending ? '计划发料日' : '预计回货日'" width="104">
        <template #default="{ row }">
          {{ row.due || '待核对' }}
          <small v-if="row.daysLate > 0" class="block text-12px text-danger">逾期 {{ row.daysLate }} 天</small>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="sending ? '目标' : '应回'" width="92" align="right">
        <template #default="{ row }">{{ amount(row.line, 'target') }}</template>
      </ElTableColumn>
      <ElTableColumn :label="sending ? '已发' : '已回'" width="92" align="right">
        <template #default="{ row }">{{ amount(row.line, 'actual') }}</template>
      </ElTableColumn>
      <ElTableColumn :label="sending ? '待发' : '尚欠'" width="92" align="right">
        <template #default="{ row }">
          <b class="font-600">{{ amount(row.line, 'remaining') }}</b>
        </template>
      </ElTableColumn>
      <ElTableColumn column-key="order" :label="sending ? '最近发料日' : '最近回货日'" width="104">
        <template #default="{ row }">{{ lastDate(row) }}</template>
      </ElTableColumn>
    </ElTable>
  </DialogShell>
</template>

<style scoped>
.item-link {
  color: var(--erp-color-selected-text);
  font-weight: 500;
}

.item-link:hover {
  text-decoration: underline;
}
</style>
