<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Plus } from '@element-plus/icons-vue';
import { deleteBom, fetchBomForEdit, fetchBoms } from '@/api/boms';
import { onPageReturn } from '@/composables/usePageActive';
import { useListPage } from '@/hooks/use-list-page';
import { useTableOrder } from '@/hooks/use-table-order';
import { formatDateTime, formatQuantity } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { Bom } from '@/types/bom';
import TaskPipeDialog from '../modules/task-pipe-dialog.vue';
import { bomStatus, sectionText } from './bom-display';
import { CATALOG_PREFIX, bomListError, buildBomQuery, newBomFilters } from './bom-query';
import type { BomFilters, BomOrdering } from './bom-query';
import { useFilterOptions } from './use-filter-options';
import { usePurchaseProblems } from './use-purchase-problems';

const router = useRouter();
const auth = useAuthStore();
const canCreate = computed(
  () => auth.hasPermission('boms.add_bom') && auth.hasPermission('production_tasks.view_productiontask')
);

const list = useListPage<Bom, BomFilters, BomOrdering>({
  filters: newBomFilters,
  ordering: '-task_number',
  fetch: state => fetchBoms(buildBomQuery(state)),
  errorMessage: bomListError,
  refreshOnReturn: true
});
const { rows, total, loading, error, draft, state, hasFilters } = list;
const { tableKey, defaultSort, handleSortChange, reset } = useTableOrder(list);
const { options, loading: optionsLoading, error: optionsError, load: loadOptions } = useFilterOptions();

const { noticeOf } = usePurchaseProblems(rows);

const deletingId = ref('');
const pipePreviewBomId = ref('');

/** ElTableColumn 的 row 没有类型，在模板里传给业务函数前标明 */
const asBom = (row: unknown) => row as Bom;

const bomRoute = (name: 'bom-preview' | 'bom-edit', row: Bom) => ({ name, params: { bomId: row.id } });
/** 采购标了问题的，点一下直接到那一行去改 */
const flaggedLineRoute = (row: Bom) => ({ ...bomRoute('bom-edit', row), query: { line: noticeOf(row).lineId } });

async function remove(row: Bom) {
  if (deletingId.value) return;
  try {
    await ElMessageBox.confirm(
      `确定永久删除“${row.bom_number}”及其明细吗？生产任务单将保留。已排产不能删除，删除后无法恢复。`,
      '确认删除 BOM',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' }
    );
  } catch {
    return;
  }
  deletingId.value = row.id;
  try {
    const { etag } = await fetchBomForEdit(row.id);
    await deleteBom(row.id, etag);
    ElMessage.success('BOM 已删除。');
    await list.load();
  } catch (cause) {
    ElMessage.error(bomListError(cause));
  } finally {
    deletingId.value = '';
  }
}

type ActionKey = 'preview' | 'task-pipes' | 'edit' | 'delete';

function rowActions(row: Bom): Array<RowAction<ActionKey>> {
  const actions: Array<RowAction<ActionKey>> = [
    { key: 'preview', label: '预览' },
    { key: 'task-pipes', label: '整单管材预览' }
  ];
  if (auth.hasPermission('boms.change_bom')) actions.push({ key: 'edit', label: '编辑' });
  if (auth.hasPermission('boms.delete_bom')) {
    actions.push({
      key: 'delete',
      label: deletingId.value === row.id ? '正在删除…' : '删除',
      danger: true,
      divided: true,
      disabled: Boolean(deletingId.value)
    });
  }
  return actions;
}

function runAction(key: ActionKey, row: Bom) {
  if (key === 'preview') router.push(bomRoute('bom-preview', row));
  else if (key === 'task-pipes') pipePreviewBomId.value = row.id;
  else if (key === 'edit') router.push(bomRoute('bom-edit', row));
  else remove(row);
}

onMounted(() => {
  list.load();
  loadOptions();
});
onPageReturn(loadOptions);
</script>

<template>
  <ListPage title="BOM 管理">
    <template #actions>
      <ElButton @click="router.push({ name: 'product-catalog' })">产品管理</ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="router.push({ name: 'bom-create' })">
        新建 BOM
      </ElButton>
    </template>

    <template v-if="optionsError" #notice>
      <ElAlert class="shrink-0" type="warning" :title="`筛选选项加载失败：${optionsError}`" :closable="false">
        <ElButton size="small" @click="loadOptions">重试选项</ElButton>
      </ElAlert>
    </template>

    <template #filters>
      <ListFilters label="筛选 BOM" @search="list.search" @reset="reset">
        <ListSearch
          v-model="draft.task_number"
          label="搜索生产任务单号"
          placeholder="搜索生产任务单号"
          @search="list.search"
        />
        <ElSelect
          v-model="draft.status"
          aria-label="确认状态"
          placeholder="确认状态：全部"
          clearable
          @change="list.search"
        >
          <ElOption label="待确认" value="PENDING_CONFIRMATION" />
          <ElOption label="已确认" value="VERIFIED" />
        </ElSelect>
        <ElSelect
          v-model="draft.category"
          aria-label="产品类别"
          placeholder="产品类别：全部"
          clearable
          :loading="optionsLoading"
          @change="list.search"
        >
          <ElOptionGroup v-if="options?.product_catalog_categories?.length" label="产品管理">
            <ElOption
              v-for="item in options.product_catalog_categories"
              :key="item.id"
              :label="item.category_name"
              :value="`${CATALOG_PREFIX}${item.id}`"
            />
          </ElOptionGroup>
          <ElOptionGroup v-if="options?.product_categories.length" label="旧产品信息">
            <ElOption
              v-for="item in options.product_categories"
              :key="item.id"
              :label="item.category_name"
              :value="item.id"
            />
          </ElOptionGroup>
        </ElSelect>
        <ElDatePicker
          :model-value="draft.updated"
          class="updated-range"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="至"
          start-placeholder="更新开始日期"
          end-placeholder="更新结束日期"
          aria-label="更新日期范围"
          clearable
          @update:model-value="draft.updated = $event ?? []"
          @change="list.search"
        />
      </ListFilters>
    </template>

    <ListTable
      :key="tableKey"
      class="is-two-line"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="BOM 列表加载失败"
      :default-sort="defaultSort"
      @sort-change="handleSortChange"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="BOM 编号" width="148" fixed="left">
        <template #default="{ row }">
          <CellLink :to="bomRoute('bom-preview', asBom(row))" :text="row.bom_number" />
        </template>
      </ElTableColumn>
      <ElTableColumn
        prop="task_number"
        label="生产任务单号"
        width="140"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      >
        <template #default="{ row }">{{ row.production_task_number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品名称 / 编码" min-width="150">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.product_name_snapshot">{{ row.product_name_snapshot || '—' }}</div>
          <div class="ellipsis-text text-secondary">
            {{ row.product_code_snapshot || row.product_number_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格 / 颜色" min-width="124">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.specification_snapshot">{{ row.specification_snapshot || '—' }}</div>
          <div class="ellipsis-text text-secondary" :title="row.product_color_snapshot">
            {{ row.product_color_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="订单数量" width="92" align="right">
        <template #default="{ row }">
          {{ formatQuantity(row.current_order_quantity, row.product_unit_name) }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="用料分区" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ sectionText(asBom(row)) }}</template>
      </ElTableColumn>
      <ElTableColumn label="确认状态" width="128">
        <template #default="{ row }">
          <StatusTag v-bind="bomStatus(asBom(row))" />
          <div v-if="noticeOf(asBom(row)).text" class="ellipsis-text text-danger" :title="noticeOf(asBom(row)).detail">
            <RouterLink
              v-if="noticeOf(asBom(row)).lineId && auth.hasPermission('boms.change_bom')"
              class="text-danger"
              :to="flaggedLineRoute(asBom(row))"
            >
              {{ noticeOf(asBom(row)).text }}
            </RouterLink>
            <template v-else>{{ noticeOf(asBom(row)).text }}</template>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="更新人 / 时间" width="130">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.updated_by_name">{{ row.updated_by_name || '—' }}</div>
          <div class="text-secondary">{{ formatDateTime(row.updated_at) }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="124" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.bom_number} 选择操作`"
            :actions="rowActions(asBom(row))"
            @select="runAction($event, asBom(row))"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">
          {{ hasFilters ? '没有符合当前条件的 BOM' : '暂无 BOM，可从生产任务单新建' }}
        </strong>
        <ElButton v-if="hasFilters" @click="reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <TaskPipeDialog
      v-if="pipePreviewBomId"
      :bom-id="pipePreviewBomId"
      @saved="list.load"
      @close="pipePreviewBomId = ''"
    />
  </ListPage>
</template>

<style scoped lang="scss">
:deep(.list-filters) > .updated-range.el-date-editor {
  width: 248px;
  flex: none;
}
</style>
