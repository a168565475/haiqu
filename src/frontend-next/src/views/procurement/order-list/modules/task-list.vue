<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Refresh } from '@element-plus/icons-vue';
import { fetchTaskOrders, setTaskOffline } from '@/api/taskOrders';
import { useListPage } from '@/hooks/use-list-page';
import { compactDecimal } from '@/utils/compactDecimal';
import { formatDate } from '@/utils/format';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { TaskOrderRow, TaskOrderTab } from '@/types/taskOrder';
import { orderErrorMessage } from '../order-error';
import { usePurchaseAccess } from '../use-purchase-access';

/** 采购单：一行是一张生产任务单。BOM 确认后自动出现在“待下单”，不用新建 */
const router = useRouter();
const { canAdd, canSubmit } = usePurchaseAccess();
const counts = ref<Record<TaskOrderTab, number>>({ todo: 0, ordered: 0, done: 0 });

const list = useListPage<TaskOrderRow & { id: string }, { tab: string; search: string; older: boolean }>({
  filters: () => ({ tab: '', search: '', older: false }),
  ordering: '',
  fetch: async ({ filters, page, pageSize }) => {
    const result = await fetchTaskOrders({
      tab: (filters.tab || 'todo') as TaskOrderTab,
      page,
      page_size: pageSize,
      ...(filters.search ? { search: filters.search } : {}),
      ...(filters.older ? { older: true } : {})
    });
    counts.value = result.meta.tabs;
    return { data: result.data.map(row => ({ ...row, id: row.production_task_id })), meta: result.meta };
  },
  errorMessage: error => orderErrorMessage(error, '采购单加载失败，请重试。'),
  refreshOnReturn: true
});
const { rows, total, loading, error, draft, state, load, search } = list;

const tab = computed<TaskOrderTab>({
  get: () => (state.filters.tab || 'todo') as TaskOrderTab,
  set: value => {
    draft.tab = value === 'todo' ? '' : value;
    search();
  }
});
const tabs = computed(() => ({
  todo: `待下单 ${counts.value.todo}`,
  ordered: `已下单 ${counts.value.ordered}`,
  done: `已到齐 ${counts.value.done}`
}));
const searching = computed(() => Boolean(state.filters.search));

const asRow = (row: unknown) => row as TaskOrderRow;
const taskRoute = (row: TaskOrderRow) => ({ name: 'purchase-task-order', params: { taskId: row.production_task_id } });

/** 一眼看出做什么、做多少；各款的颜色和数量停留时再看 */
function productText(row: TaskOrderRow) {
  const names = [...new Set(row.products.map(item => item.product_name))].join('、');
  const quantity = row.products.reduce((sum, item) => sum + Number(item.quantity), 0).toLocaleString('zh-CN');
  return `${names} ${quantity}${row.products.length > 1 ? ` · ${row.products.length} 款` : ''}`;
}
const productDetail = (row: TaskOrderRow) =>
  row.products
    .map(item => [item.product_name, item.color_name, compactDecimal(item.quantity)].filter(Boolean).join(' '))
    .join('\n');

function resetSearch() {
  draft.search = '';
  return search();
}

const changing = ref('');
async function setOffline(row: TaskOrderRow, offline: boolean) {
  if (offline) {
    const confirmed = await ElMessageBox.confirm(
      `${row.task_number} 会从“待下单”移走，在“已到齐”里可以撤销。`,
      '这张不在系统里下单',
      { confirmButtonText: '确定', cancelButtonText: '取消' }
    ).catch(() => null);
    if (!confirmed) return;
  }
  changing.value = row.production_task_id;
  try {
    await setTaskOffline(row.production_task_id, offline);
    await load();
  } catch (cause) {
    ElMessage.error(orderErrorMessage(cause, '操作失败，请重试。'));
  } finally {
    changing.value = '';
  }
}

onMounted(load);
</script>

<template>
  <ListPage title="采购单">
    <template #actions>
      <ElButton :icon="Refresh" @click="load">刷新</ElButton>
      <ElButton class="ml-0!" @click="router.push({ name: 'purchase-orders', query: { view: 'orders' } })">
        打样采购
      </ElButton>
      <ElButton class="ml-0!" data-testid="purchase-tracking-entry" @click="router.push({ name: 'purchase-tracking' })">
        采购跟踪
      </ElButton>
    </template>

    <template #filters>
      <ListFilters label="筛选采购单" @search="search" @reset="resetSearch">
        <ListSearch v-model="draft.search" label="搜索采购单" placeholder="任务单号、产品或供应商" @search="search" />
      </ListFilters>
    </template>

    <div class="flex shrink-0 items-center px-14px pb-8px">
      <UnderlineTabs v-model="tab" :items="tabs" label="采购单状态" />
      <ElCheckbox v-if="tab === 'todo'" v-model="draft.older" class="ml-auto mr-6px!" @change="search">
        显示更早的
      </ElCheckbox>
    </div>

    <ListTable
      :rows="rows"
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
      <ElTableColumn label="任务单号" min-width="170" fixed="left">
        <template #default="{ row }">
          <div class="flex items-center gap-8px">
            <CellLink :to="taskRoute(asRow(row))" :text="row.task_number" />
            <StatusTag v-if="row.is_older" class="shrink-0" tone="neutral" label="上线前的" />
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="260">
        <template #default="{ row }">
          <span class="block truncate" :title="productDetail(asRow(row))">{{ productText(asRow(row)) }}</span>
        </template>
      </ElTableColumn>
      <template v-if="tab === 'todo'">
        <ElTableColumn key="pending" label="待下单" min-width="170">
          <template #default="{ row }">
            {{ row.pending_line_count }} 行
            <StatusTag
              v-if="row.problem_line_count"
              class="ml-6px"
              tone="waiting"
              :label="`${row.problem_line_count} 行有问题`"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn key="ordered" label="已下单" width="120">
          <template #default="{ row }">
            <template v-if="row.ordered_supplier_count">{{ row.ordered_supplier_count }} 家供应商</template>
            <span v-else class="text-secondary">还没下过</span>
          </template>
        </ElTableColumn>
        <ElTableColumn key="confirmed" label="BOM 确认" width="116">
          <template #default="{ row }">{{ formatDate(row.bom_confirmed_at) }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn v-else-if="tab === 'ordered'" key="waiting" label="还没到齐的供应商" min-width="320">
        <template #default="{ row }">
          <div class="flex flex-wrap gap-6px py-6px">
            <StatusTag v-for="name in row.waiting_suppliers" :key="name" tone="active" :label="name" />
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn v-else key="state" label="情况" min-width="160">
        <template #default="{ row }">
          <StatusTag v-if="row.ordered_offline" tone="neutral" label="不在系统里下单" />
          <StatusTag v-else tone="done" label="已到齐" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="订单交期" width="116">
        <template #default="{ row }">{{ formatDate(row.delivery_date) }}</template>
      </ElTableColumn>
      <ElTableColumn :width="tab === 'todo' ? 236 : 110" align="right" fixed="right">
        <template #default="{ row }">
          <template v-if="tab === 'todo' && canAdd">
            <ElButton
              v-if="canSubmit"
              link
              type="primary"
              :loading="changing === row.production_task_id"
              @click="setOffline(asRow(row), true)"
            >
              这张不在系统里下单
            </ElButton>
            <ElButton type="primary" size="small" @click="router.push(taskRoute(asRow(row)))">去下单</ElButton>
          </template>
          <ElButton
            v-else-if="row.ordered_offline && canSubmit"
            link
            type="primary"
            :loading="changing === row.production_task_id"
            @click="setOffline(asRow(row), false)"
          >
            撤销
          </ElButton>
          <ElButton v-else size="small" @click="router.push(taskRoute(asRow(row)))">打开</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ searching ? '没有找到' : '这里没有任务单' }}</strong>
        <ElButton v-if="searching" @click="resetSearch">清除搜索</ElButton>
      </template>
    </ListTable>
  </ListPage>
</template>
