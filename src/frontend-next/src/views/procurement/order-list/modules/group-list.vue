<script setup lang="ts">
import { computed, defineAsyncComponent, onDeactivated, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import type { RouteLocationRaw } from 'vue-router';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { fetchPurchaseGroupFilterOptions, fetchPurchaseGroups } from '@/api/purchaseGroups';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { useListPage } from '@/hooks/use-list-page';
import { formatDate } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TodoNotice from '@/components/list/todo-notice.vue';
import type { PurchaseGroup, PurchaseGroupFilterOptions } from '@/types/purchaseGroup';
import type { RowAction } from '@/components/list/row-action';
import { errorResponse } from '../../list-error';
import { purchaseGroupDeletionBlock } from '../../purchaseGroupDeletion';
import { canFillFirstPurchaseBatch, purchaseGroupBatchCount } from '../../purchaseGroupDisplay';
import { groupProducts, groupStatusTag, totalPurchaseProgress } from '../group-display';
import { useGroupRemoval } from '../use-group-removal';
import ProductCell from './product-cell.vue';

const props = defineProps<{ canAdd: boolean; canDelete?: boolean; packaging?: boolean }>();
const router = useRouter();
const newFilters = () => ({ production_task_id: '' });

/** 还没下单的任务多数连采购需求都没建，列表里看不到 */
const UnstartedDialog = defineAsyncComponent(() => import('@/views/workbench/purchase/modules/items-dialog.vue'));
const todos = useMenuTodoStore();
const unstarted = computed(() => (props.packaging ? 0 : (todos.counts['purchase-orders'] ?? 0)));
const unstartedOpen = ref(false);
onDeactivated(() => {
  unstartedOpen.value = false;
});

let loadVersion = 0;

const list = useListPage<PurchaseGroup, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: ({ filters, page, pageSize }) => {
    loadVersion += 1;
    const query = {
      page,
      page_size: pageSize,
      ...(filters.production_task_id ? { production_task_id: filters.production_task_id } : {})
    };
    return props.packaging ? fetchPurchaseGroups(query, true) : fetchPurchaseGroups(query);
  },
  errorMessage: error => errorResponse(error)?.data?.error?.message || '采购需求加载失败，请重试。',
  refreshOnReturn: true
});
const { rows, total, loading, error: errorMessage, draft, state, hasFilters, load, search } = list;
const { deletingId, deleteError, removeGroup } = useGroupRemoval({
  list,
  loadVersion: () => loadVersion,
  packaging: () => Boolean(props.packaging),
  canDelete: () => Boolean(props.canDelete)
});

const tasks = ref<PurchaseGroupFilterOptions['production_tasks']>([]);
const optionsError = ref('');

async function loadOptions(): Promise<void> {
  optionsError.value = '';
  try {
    const options = await (props.packaging ? fetchPurchaseGroupFilterOptions(true) : fetchPurchaseGroupFilterOptions());
    tasks.value = options.production_tasks;
  } catch {
    optionsError.value = '生产订单筛选选项加载失败。';
  }
}

const displayRows = computed(() =>
  rows.value.map(row => {
    const products = groupProducts(row);
    return {
      id: row.id,
      row,
      products,
      product: products[0],
      statusTag: groupStatusTag(row),
      totalPercent: totalPurchaseProgress(row.progress)
    };
  })
);
type DisplayRow = (typeof displayRows.value)[number];
/** ElTableColumn 的 row 没有类型，在模板里先标明 */
const asDisplay = (row: unknown) => row as DisplayRow;

const title = computed(() => (props.packaging ? '包材采购' : '采购需求'));
const createRoute = computed(() => ({ name: props.packaging ? 'packaging-purchase-create' : 'purchase-order-create' }));

const detailRoute = (row: PurchaseGroup): RouteLocationRaw => ({
  name: props.packaging ? 'packaging-purchase-detail' : 'purchase-group-detail',
  params: { id: row.id }
});

type GroupAction = 'fill' | 'view' | 'sheets' | 'remove';

function rowActions(row: PurchaseGroup): Array<RowAction<GroupAction>> {
  const actions: Array<RowAction<GroupAction>> = [];
  if (props.canAdd && canFillFirstPurchaseBatch(row, props.packaging)) actions.push({ key: 'fill', label: '填写采购' });
  actions.push({ key: 'view', label: '查看' });
  const hasConfirmedBatch = row.batches.some(batch => batch.status !== 'DRAFT');
  actions.push({
    key: 'sheets',
    label: '采购表格',
    disabled: !hasConfirmedBatch,
    title: hasConfirmedBatch ? undefined : '确认采购批次后可查看采购表格'
  });
  if (props.canDelete) {
    const deletionBlock = purchaseGroupDeletionBlock(row);
    actions.push({
      key: 'remove',
      label: '删除',
      danger: true,
      divided: true,
      disabled: Boolean(deletionBlock || deletingId.value),
      title: deletionBlock || undefined
    });
  }
  return actions;
}

const actionHandlers: Record<GroupAction, (row: PurchaseGroup) => unknown> = {
  fill: row =>
    router.push(
      props.packaging
        ? { name: 'packaging-purchase-batch', query: { group_ids: [row.id] } }
        : { name: 'purchase-batch-create', params: { groupId: row.id } }
    ),
  view: row => router.push(detailRoute(row)),
  sheets: row =>
    router.push({
      name: 'supplier-purchase-sheets',
      query: { purchase_group_id: row.id, ...(props.packaging ? { purchase_scope: 'PACKAGING' } : {}) }
    }),
  remove: removeGroup
};

onMounted(() => {
  load();
  loadOptions();
});
</script>

<template>
  <ListPage :title="title">
    <template #actions>
      <ElButton :icon="Refresh" @click="load">刷新</ElButton>
      <ElButton
        v-if="packaging"
        @click="
          router.push({ name: 'purchase-return-records', query: { purchase_scope: 'PACKAGING', from: 'orders' } })
        "
      >
        包材退货
      </ElButton>
      <ElButton v-else data-testid="purchase-tracking-entry" @click="router.push({ name: 'purchase-tracking' })">
        采购跟踪
      </ElButton>
      <ElButton v-if="canAdd" type="primary" :icon="Plus" @click="router.push(createRoute)">新建{{ title }}</ElButton>
    </template>

    <template v-if="unstarted || optionsError || deleteError" #notice>
      <TodoNotice v-if="unstarted" :text="`${unstarted} 张任务的 BOM 已确认，还没下单`" @open="unstartedOpen = true" />
      <ElAlert v-if="optionsError" class="shrink-0" type="warning" :title="optionsError" :closable="false" show-icon>
        <ElButton link type="primary" @click="loadOptions">重试选项</ElButton>
      </ElAlert>
      <ElAlert
        v-if="deleteError"
        class="shrink-0"
        type="error"
        :title="deleteError"
        show-icon
        @close="deleteError = ''"
      />
    </template>

    <template #filters>
      <ListFilters :label="`筛选${title}`" @search="search" @reset="list.reset">
        <ElSelect
          v-model="draft.production_task_id"
          class="w-280px!"
          filterable
          clearable
          placeholder="全部生产订单"
          aria-label="采购需求按生产订单筛选"
          @change="search"
        >
          <ElOption
            v-for="task in tasks"
            :key="task.id"
            :value="task.id"
            :label="`${task.task_number} · ${task.order_number}`"
          />
        </ElSelect>
      </ListFilters>
    </template>

    <ListTable
      :rows="displayRows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="errorMessage"
      :error-title="`${title}加载失败`"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="采购需求单号" min-width="136" fixed="left">
        <template #default="{ row: { row } }">
          <CellLink :to="detailRoute(row)" :text="row.group_number" />
          <div v-if="row.combined_into_group_id" class="text-12px text-secondary leading-16px">已并入合并需求</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="生产任务单号" min-width="108" show-overflow-tooltip>
        <template #default="{ row: { row } }">{{ row.production_task_number_snapshot || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="96">
        <template #default="{ row: { products } }">
          <ProductCell v-if="products.length" :products="products" show-quantity />
          <template v-else>来源待核对</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="88" show-overflow-tooltip>
        <template #default="{ row: { product } }">{{ product?.specification || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="68" show-overflow-tooltip>
        <template #default="{ row: { product } }">{{ product?.color || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="60" show-overflow-tooltip>
        <template #default="{ row: { product } }">{{ product?.material || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="订单量" min-width="70" align="right" show-overflow-tooltip>
        <template #default="{ row: { product } }">{{ product?.quantity || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="订单交期" width="92">
        <template #default="{ row: { row } }">{{ formatDate(row.order_delivery_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="采购进度" width="188">
        <template #default="{ row }">
          <div class="flex-y-center gap-8px">
            <span class="min-w-0 flex-y-center flex-1 gap-8px" data-testid="purchase-group-total-progress">
              <template v-if="row.totalPercent !== null">
                <ElProgress
                  class="flex-1"
                  :percentage="row.totalPercent"
                  :show-text="false"
                  :stroke-width="8"
                  :status="asDisplay(row).row.progress.status === 'COMPLETED' ? 'success' : undefined"
                  :aria-label="`总采购进度 ${row.totalPercent}%`"
                />
                <span class="w-40px text-right tabular-nums">{{ row.totalPercent }}%</span>
              </template>
              <template v-else>待核对</template>
            </span>
            <span class="w-68px shrink-0 text-12px text-secondary" data-testid="purchase-group-satisfied">
              {{ row.row.progress.satisfied_line_count }} / {{ row.row.progress.line_count }} 项达标
            </span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="批次" width="48" align="right">
        <template #default="{ row: { row } }">{{ purchaseGroupBatchCount(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="84">
        <template #default="{ row: { statusTag } }"><StatusTag v-bind="statusTag" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="160" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.row.group_number} 选择操作`"
            :actions="rowActions(asDisplay(row).row)"
            @select="actionHandlers[$event](asDisplay(row).row)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? `没有符合当前条件的${title}` : '暂无采购需求' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>
    <UnstartedDialog
      v-if="unstartedOpen"
      category="unstarted"
      title="BOM 已确认未下单"
      @close="unstartedOpen = false"
    />
  </ListPage>
</template>
