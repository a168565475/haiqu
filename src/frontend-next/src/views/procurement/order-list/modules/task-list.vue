<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchTaskOrders, setTaskOffline } from '@/api/taskOrders';
import { useListPage } from '@/hooks/use-list-page';
import { formatDate, formatQuantity } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { RowAction } from '@/components/list/row-action';
import type { StatusTone } from '@/components/list/status-tone';
import type { TaskOrderFilter, TaskOrderRow, TaskOrderStatus } from '@/types/taskOrder';
import { orderErrorMessage } from '../order-error';
import { usePurchaseAccess } from '../use-purchase-access';
import ProductCell from './product-cell.vue';

/** 采购单：一行是一张生产任务单，全部状态在一张表里。BOM 确认后自动出现，不用新建 */
const router = useRouter();
const { canAdd, canSubmit } = usePurchaseAccess();
const openCount = ref(0);

const statusTags: Record<TaskOrderStatus, { label: string; tone: StatusTone }> = {
  PENDING: { label: '待采购', tone: 'neutral' },
  PURCHASING: { label: '采购中', tone: 'active' },
  DONE: { label: '已采购', tone: 'done' }
};
const statusOptions: Array<{ value: TaskOrderFilter; label: string }> = [
  { value: 'OPEN', label: '没下完单' },
  { value: 'PENDING', label: '待采购' },
  { value: 'PURCHASING', label: '采购中' },
  { value: 'DONE', label: '已采购' }
];

const list = useListPage<TaskOrderRow & { id: string }, { status: string; search: string }>({
  filters: () => ({ status: '', search: '' }),
  ordering: '',
  fetch: async ({ filters, page, pageSize }) => {
    const result = await fetchTaskOrders({
      page,
      page_size: pageSize,
      ...(filters.status ? { status: filters.status as TaskOrderFilter } : {}),
      ...(filters.search ? { search: filters.search } : {})
    });
    openCount.value = result.meta.open_count;
    return { data: result.data.map(row => ({ ...row, id: row.production_task_id })), meta: result.meta };
  },
  errorMessage: error => orderErrorMessage(error, '采购单加载失败，请重试。'),
  refreshOnReturn: true
});
const { rows, total, loading, error, draft, state, hasFilters, load, search } = list;

const displayRows = computed(() =>
  rows.value.map(row => ({
    id: row.id,
    row,
    products: row.products.map(item => ({
      name: item.product_name,
      specification: item.specification,
      color: item.color_name,
      material: item.material,
      quantity: formatQuantity(item.quantity, item.unit_name)
    }))
  }))
);
type DisplayRow = (typeof displayRows.value)[number];
/** ElTableColumn 的 row 没有类型，在模板里先标明 */
const asRow = (row: unknown) => (row as DisplayRow).row;

const taskRoute = (row: TaskOrderRow) => ({ name: 'purchase-task-order', params: { taskId: row.production_task_id } });

function showOpen() {
  draft.status = 'OPEN';
  draft.search = '';
  return search();
}

type Action = 'open' | 'mark' | 'undo';

function rowActions(row: TaskOrderRow): Array<RowAction<Action>> {
  const unfinished = row.status !== 'DONE';
  const actions: Array<RowAction<Action>> = [{ key: 'open', label: unfinished && canAdd.value ? '去采购' : '查看' }];
  if (!canSubmit.value || !canAdd.value) return actions;
  if (unfinished) actions.push({ key: 'mark', label: '标为已采购', inMenu: true });
  else if (row.ordered_offline) actions.push({ key: 'undo', label: '撤销已采购', inMenu: true });
  return actions;
}

async function markPurchased(row: TaskOrderRow, purchased: boolean) {
  if (purchased) {
    const confirmed = await ElMessageBox.confirm(
      `${row.task_number} 已经在系统外买过了，不用再在这里下单。标错了可以撤销。`,
      '标为已采购',
      { confirmButtonText: '确定', cancelButtonText: '取消' }
    ).catch(() => null);
    if (!confirmed) return;
  }
  try {
    await setTaskOffline(row.production_task_id, purchased);
    await load();
  } catch (cause) {
    ElMessage.error(orderErrorMessage(cause, '操作失败，请重试。'));
  }
}

function select(action: Action, row: TaskOrderRow) {
  return action === 'open' ? router.push(taskRoute(row)) : markPurchased(row, action === 'mark');
}

onMounted(load);
</script>

<template>
  <ListPage title="采购单">
    <template #actions>
      <ElButton v-if="openCount" class="mr-4px" link type="primary" data-testid="open-count" @click="showOpen">
        {{ openCount }} 张没下完单
      </ElButton>
      <ListSearch
        v-model="draft.search"
        class="w-240px!"
        label="搜索采购单"
        placeholder="任务单号、产品或供应商"
        @search="search"
      />
      <ElSelect
        v-model="draft.status"
        class="w-140px!"
        clearable
        value-on-clear=""
        placeholder="状态：全部"
        aria-label="采购状态筛选"
        @change="search"
      >
        <ElOption v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
      </ElSelect>
      <ElButton @click="router.push({ name: 'purchase-orders', query: { view: 'orders' } })">打样采购</ElButton>
      <ElButton class="ml-0!" data-testid="purchase-tracking-entry" @click="router.push({ name: 'purchase-tracking' })">
        采购跟踪
      </ElButton>
    </template>

    <ListTable
      :rows="displayRows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="采购单加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="生产任务单号" min-width="118" fixed="left">
        <template #default="{ row }"><CellLink :to="taskRoute(asRow(row))" :text="asRow(row).task_number" /></template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="140">
        <template #default="{ row: { products } }"><ProductCell :products="products" show-quantity /></template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="112" show-overflow-tooltip>
        <template #default="{ row: { products } }">{{ products[0]?.specification || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="96" show-overflow-tooltip>
        <template #default="{ row: { products } }">{{ products[0]?.color || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="88" show-overflow-tooltip>
        <template #default="{ row: { products } }">{{ products[0]?.material || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="订单量" min-width="92" align="right" show-overflow-tooltip>
        <template #default="{ row: { products } }">{{ products[0]?.quantity || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="订单交期" width="104">
        <template #default="{ row }">{{ formatDate(asRow(row).delivery_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="采购进度" width="148">
        <template #default="{ row }">
          <div class="flex-y-center gap-8px" data-testid="purchase-progress">
            <ElProgress
              class="flex-1"
              :percentage="asRow(row).progress_percent"
              :show-text="false"
              :stroke-width="8"
              :status="asRow(row).status === 'DONE' ? 'success' : undefined"
              :aria-label="`采购进度 ${asRow(row).progress_percent}%`"
            />
            <span class="w-36px text-right tabular-nums">{{ asRow(row).progress_percent }}%</span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="84">
        <template #default="{ row }"><StatusTag v-bind="statusTags[asRow(row).status]" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="136" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${asRow(row).task_number} 选择操作`"
            :actions="rowActions(asRow(row))"
            @select="select($event, asRow(row))"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有找到' : '还没有采购单' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>
  </ListPage>
</template>
