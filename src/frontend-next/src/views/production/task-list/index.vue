<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import { Plus, Upload } from '@element-plus/icons-vue';
import {
  deleteProductionTask,
  exportProductionTasks,
  fetchProductionTask,
  fetchProductionTasks
} from '@/api/productionTasks';
import { useListPage } from '@/hooks/use-list-page';
import { downloadBlob, exportFilename } from '@/utils/download';
import { formatDate } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import CellLink from '@/components/list/cell-link.vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import ProductionTaskScheduleDialog from '@/components/productionScheduling/ProductionTaskScheduleDialog.vue';
import type { ProductionTaskListItem } from '@/types/productionTask';
import { localAmountTotal, productDetailRows, productLabel, quantityWithUnits } from '../productionTaskDisplay';
import CostDialog from './modules/cost-dialog.vue';
import LifecycleDialog from './modules/lifecycle-dialog.vue';
import ProductTooltip from './modules/product-tooltip.vue';
import TaskFilters from './modules/task-filters.vue';
import { taskErrorMessage, taskExportErrorMessage } from './task-error';
import { buildTaskQuery, newTaskFilters } from './task-query';
import type { TaskFilters as TaskFilterValues } from './task-query';
import { bomStatusTone, purchaseStatusTone, taskStatusTone } from './task-status';
import { useTaskAccess } from './use-task-access';
import type { TaskAction } from './use-task-access';

/** 正式站打包时 DEV 为 false，这个按钮的代码不会带进去 */
const LocalSyncButton = import.meta.env.DEV
  ? defineAsyncComponent(() => import('./modules/local-sync-button.vue'))
  : null;

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const canSyncLocal = computed(() => LocalSyncButton !== null && auth.user?.is_superuser === true);
const { pmcApproval, canCreate, canDelete, rowActions } = useTaskAccess();

const list = useListPage<ProductionTaskListItem, TaskFilterValues>({
  filters: newTaskFilters,
  ordering: '-created_at',
  fetch: state => fetchProductionTasks(buildTaskQuery(state)),
  errorMessage: taskErrorMessage,
  refreshOnReturn: true
});
const { rows, total, loading, error, draft, state, hasFilters } = list;

const lifecycleDialog = ref<InstanceType<typeof LifecycleDialog>>();
const costDialog = ref<InstanceType<typeof CostDialog>>();
const productTooltip = ref<InstanceType<typeof ProductTooltip>>();
const scheduleVisible = ref(false);
const scheduleTask = ref<ProductionTaskListItem | null>(null);
const deletingId = ref('');

/** ElTableColumn 的 row 没有类型，在模板里传给业务函数前标明 */
const asTask = (row: unknown) => row as ProductionTaskListItem;

const taskRoute = (taskId: string, name = 'production-task-detail') => ({ name, params: { taskId } });

/** 列表只显示第一个产品的属性，全部产品在悬停浮层里 */
function firstProduct(row: ProductionTaskListItem) {
  const [detail] = productDetailRows(row.products.slice(0, 1));
  return detail ?? { name: '未添加产品', specification: '—', material: '—', color: '—' };
}

async function remove(row: ProductionTaskListItem) {
  if (deletingId.value || !canDelete(row)) return;
  deletingId.value = row.id;
  try {
    const { data, etag } = await fetchProductionTask(row.id);
    if (!canDelete(data)) {
      ElMessage.warning('当前任务没有删除权限。');
      return;
    }
    if (!etag) {
      ElMessage.error('未取得任务版本，请刷新后重试。');
      return;
    }
    await ElMessageBox.confirm(
      `确定永久删除生产任务单 ${data.task_number} 及其全部 BOM 和明细？删除后不可恢复。已有排产记录的任务不能删除。`,
      '删除生产任务单',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' }
    );
    await deleteProductionTask(row.id, etag);
    ElMessage.success('生产任务单已删除。');
    await list.load();
  } catch (cause) {
    if (cause === 'cancel' || cause === 'close') return;
    const outdated = isAxiosError(cause) && [409, 412, 428].includes(cause.response?.status ?? 0);
    ElMessage.error(`${taskErrorMessage(cause)}${outdated ? ' 请刷新列表后重试。' : ''}`);
  } finally {
    deletingId.value = '';
  }
}

const actionHandlers: Record<TaskAction, (row: ProductionTaskListItem) => unknown> = {
  view: row => router.push(taskRoute(row.id)),
  edit: row => router.push(taskRoute(row.id, 'production-task-edit')),
  confirm: row => router.push({ ...taskRoute(row.id), query: { pmc: 'confirm' } }),
  cost: row => costDialog.value?.open(row),
  schedule: row => {
    scheduleTask.value = row;
    scheduleVisible.value = true;
  },
  finish: row => lifecycleDialog.value?.open(row, 'finish'),
  cancel: row => lifecycleDialog.value?.open(row, 'cancel'),
  delete: remove
};

const exporting = ref(false);

async function exportList() {
  exporting.value = true;
  try {
    const { blob, count } = await exportProductionTasks(buildTaskQuery(state));
    downloadBlob(blob, exportFilename('生产任务单'));
    ElMessage.success(`已导出当前筛选的全部 ${count ?? total.value} 条生产任务单。`);
  } catch (cause) {
    ElMessage.error(await taskExportErrorMessage(cause));
  } finally {
    exporting.value = false;
  }
}

/** 其他页面用 ?finish=任务ID 打开本页并直接弹出完结窗口 */
async function openFinishFromUrl() {
  const { finish } = route.query;
  if (typeof finish !== 'string' || !finish) return;
  try {
    const { data } = await fetchProductionTask(finish);
    await lifecycleDialog.value?.open(data, 'finish');
  } catch (cause) {
    ElMessage.error(taskErrorMessage(cause));
  }
  if (router.currentRoute.value.path !== route.path) return;
  const { finish: _finish, ...query } = route.query;
  await router.replace({ query });
}

onMounted(() => {
  list.load();
  openFinishFromUrl();
});
</script>

<template>
  <ListPage title="生产任务单">
    <template #actions>
      <ElButton :icon="Upload" :loading="exporting" :disabled="!total" @click="exportList">导出</ElButton>
      <component :is="LocalSyncButton" v-if="canSyncLocal" @synced="list.load()" />
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="router.push({ name: 'production-task-create' })">
        新建生产任务单
      </ElButton>
    </template>

    <template #filters>
      <TaskFilters v-model="draft" :pmc-approval="pmcApproval" @search="list.search" @reset="list.reset" />
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="生产任务单加载失败"
      @cell-mouse-enter="
        (row: ProductionTaskListItem, _: unknown, cell: HTMLElement) => productTooltip?.show(row, cell)
      "
      @cell-mouse-leave="productTooltip?.hide()"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="任务编号" min-width="126" fixed="left">
        <template #default="{ row }"><CellLink :to="taskRoute(row.id)" :text="row.task_number" /></template>
      </ElTableColumn>
      <ElTableColumn label="销售订单" min-width="112" show-overflow-tooltip>
        <template #default="{ row }">{{ row.source_sales_order_number || '手动创建' }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="160" class-name="product-cell">
        <template #default="{ row }">
          <div
            class="flex gap-6px"
            tabindex="0"
            @focus="productTooltip?.show(asTask(row), $event.currentTarget as HTMLElement)"
            @blur="productTooltip?.hide()"
          >
            <span class="min-w-0 ellipsis-text">
              {{ row.products[0] ? productLabel(row.products[0]) : '未添加产品' }}
            </span>
            <span v-if="row.products.length > 1" class="shrink-0 text-primary font-600">
              +{{ row.products.length - 1 }}
            </span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="100">
        <template #default="{ row }">
          <div class="ellipsis-text">{{ firstProduct(asTask(row)).specification }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="76">
        <template #default="{ row }">
          <div class="ellipsis-text">{{ firstProduct(asTask(row)).material }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="80">
        <template #default="{ row }">
          <div class="ellipsis-text">{{ firstProduct(asTask(row)).color }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="数量" min-width="84" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ quantityWithUnits(row.products) }}</template>
      </ElTableColumn>
      <ElTableColumn label="人民币金额合计" min-width="120" align="right" show-overflow-tooltip>
        <template #default="{ row }">¥ {{ localAmountTotal(row.products) }}</template>
      </ElTableColumn>
      <ElTableColumn label="交期" min-width="94">
        <template #default="{ row }">{{ formatDate(row.delivery_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="业务员" min-width="72" show-overflow-tooltip>
        <template #default="{ row }">{{ row.salesperson.display_name }}</template>
      </ElTableColumn>
      <ElTableColumn label="跟单员" min-width="72" show-overflow-tooltip>
        <template #default="{ row }">
          {{
            asTask(row)
              .followers.map(item => item.display_name)
              .join('、') || '待选择'
          }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="92">
        <template #default="{ row }">
          <StatusTag :label="row.status_display" :tone="taskStatusTone[asTask(row).status]" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="BOM状态" width="92">
        <template #default="{ row }">
          <StatusTag
            :label="row.bom_status_display || '未建立'"
            :tone="bomStatusTone[asTask(row).bom_status ?? 'NOT_CREATED']"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购状态" width="98">
        <template #default="{ row }">
          <StatusTag
            :label="row.purchase_status_display || '未发起'"
            :tone="purchaseStatusTone[asTask(row).purchase_status ?? 'NOT_STARTED']"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="124" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`选择生产任务 ${row.task_number} 的操作`"
            :actions="rowActions(asTask(row), Boolean(deletingId))"
            @select="actionHandlers[$event](asTask(row))"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合当前条件的生产任务单' : '暂无生产任务单' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <ProductTooltip ref="productTooltip" />
    <ProductionTaskScheduleDialog v-model="scheduleVisible" :task="scheduleTask" @saved="list.load" />
    <CostDialog ref="costDialog" />
    <LifecycleDialog ref="lifecycleDialog" @done="list.load" />
  </ListPage>
</template>
