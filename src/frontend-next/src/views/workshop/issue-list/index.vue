<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { Refresh } from '@element-plus/icons-vue';
import { fetchMaterialIssueOptions, fetchMaterialIssues } from '@/api/materialIssues';
import { onPageReturn } from '@/composables/usePageActive';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { MaterialIssueOptions } from '@/types/materialIssue';
import DocGuideEntry from '@/components/guide/doc-guide-entry.vue';
import { guideState } from '@/components/guide/guide-start';
import GuideEntry from '../guide/guide-entry.vue';
import DirectIssuePicker from '../material-issues/DirectIssuePicker.vue';
import { issueOrderingOptions, issueStatusOptions, statusTag, toListRow } from './issue-row';
import type { IssueListRow, IssueOrdering } from './issue-row';
import { fixGuide, reviewGuide } from './review-guide';

const newFilters = () => ({
  search: '',
  status: '',
  workshop_id: '',
  recipient_id: '',
  production_task_id: '',
  product_line_id: ''
});
type Filters = ReturnType<typeof newFilters>;

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const errorMessage = (error: unknown) => apiErrorMessage(error, { fallback: '车间领料列表加载失败。' });

const canIssueDirectly = computed(() => canOpenPage('material-issue-direct-new', auth));
const directPicker = ref(false);
const canCreate = computed(
  () =>
    Boolean(auth.user?.is_superuser) ||
    ['add_materialissue', 'view_materialissue'].every(code => auth.hasPermission(`material_issues.${code}`))
);
const canReview = computed(
  () => Boolean(auth.user?.is_superuser) || auth.hasPermission('material_issues.review_materialissue')
);
const canFix = computed(
  () => Boolean(auth.user?.is_superuser) || auth.hasPermission('material_issues.change_materialissue')
);
const options = ref<MaterialIssueOptions>({ production_tasks: [], workshops: [], recipients: [] });

/** 从排产进来时只看这个任务和产品的领料单，不显示筛选区 */
const hasPlanContext = computed(() => Boolean(route.query.production_task_id || route.query.product_line_id));

// 再点菜单时地址栏不带任务，要回到全部领料单。必须早于 useListPage 的监听，否则旧任务会被写回地址栏
watch(
  () => route.query,
  () => {
    if (!hasPlanContext.value) clearPlanContext();
  }
);

const list = useListPage<IssueListRow, Filters, IssueOrdering>({
  filters: newFilters,
  ordering: '-created_at',
  fetch: async ({ filters, page, pageSize, ordering }) => {
    const result = await fetchMaterialIssues({ ...filters, ordering, page, page_size: pageSize });
    return { data: result.data.map(toListRow), meta: result.meta };
  },
  errorMessage
});
const { rows, total, loading, error, draft, state, hasFilters } = list;

function clearPlanContext() {
  if (!state.filters.production_task_id && !state.filters.product_line_id) return;
  const cleared = { production_task_id: '', product_line_id: '' };
  Object.assign(state.filters, cleared);
  Object.assign(draft, cleared);
  list.changePage(1);
}

const recipients = computed(() =>
  options.value.recipients.filter(item => !draft.workshop_id || item.workshop_id === draft.workshop_id)
);

function changeWorkshop() {
  if (!recipients.value.some(item => item.id === draft.recipient_id)) draft.recipient_id = '';
}

/** 带上当前筛选，详情里返回列表时还能还原 */
const detailRoute = (issueId: string) => ({
  name: 'material-issue-detail',
  params: { issueId },
  query: route.query
});

function open(row: IssueListRow) {
  router.push(detailRoute(row.id));
}

async function loadOptions() {
  try {
    options.value = await fetchMaterialIssueOptions();
  } catch (cause) {
    ElMessage.error(errorMessage(cause));
  }
}

onPageReturn(() => {
  if (canIssueDirectly.value) list.load();
});
onMounted(() => {
  loadOptions();
  list.load();
});
</script>

<template>
  <ListPage class="issue-page" title="车间领料">
    <template #actions>
      <span v-if="!canIssueDirectly" class="self-center text-secondary">生产领料从作业计划发起。</span>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <GuideEntry v-if="canCreate" :topics="['issue']" />
      <DocGuideEntry
        v-if="canFix"
        :guides="[fixGuide]"
        @pick="router.push({ ...detailRoute($event), state: { ...guideState, purpose: 'fix' } })"
      />
      <DocGuideEntry
        v-if="canReview"
        :guides="[reviewGuide]"
        @pick="router.push({ ...detailRoute($event), state: guideState })"
      />
      <ElButton v-if="canIssueDirectly" type="primary" @click="directPicker = true">直接领料</ElButton>
    </template>

    <template v-if="!hasPlanContext" #filters>
      <ListFilters label="筛选领料单" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.search"
          class="w-224px!"
          label="搜索领料单号、订单或领料人"
          placeholder="领料单号、订单、领料人"
          @search="list.search"
        />
        <ElSelect v-model="draft.status" class="w-144px!" aria-label="状态" placeholder="状态：全部" clearable>
          <ElOption v-for="item in issueStatusOptions" :key="item.value" v-bind="item" />
        </ElSelect>
        <ElSelect
          v-model="draft.workshop_id"
          class="w-144px!"
          aria-label="车间"
          placeholder="车间：全部"
          clearable
          @change="changeWorkshop"
        >
          <ElOption v-for="item in options.workshops" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
        <ElSelect
          v-model="draft.recipient_id"
          class="w-144px!"
          aria-label="领料人"
          placeholder="领料人：全部"
          clearable
          filterable
        >
          <ElOption v-for="item in recipients" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
        <ElSelect
          :model-value="state.ordering"
          class="w-144px!"
          aria-label="排序"
          @update:model-value="list.changeOrdering"
        >
          <ElOption v-for="item in issueOrderingOptions" :key="item.value" v-bind="item" />
        </ElSelect>
      </ListFilters>
    </template>

    <ListTable
      class="is-two-line"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="车间领料列表加载失败"
      @retry="list.load"
      @row-dblclick="open"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="领料单号" width="156" fixed="left">
        <template #default="{ row }"><CellLink :to="detailRoute(row.id)" :text="row.issue_number" /></template>
      </ElTableColumn>
      <ElTableColumn label="生产任务单号" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-500">{{ row.production_task?.task_number || '—' }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="92">
        <template #default="{ row }">
          <StatusTag v-bind="statusTag(row)" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="发起来源" width="80">
        <template #default="{ row }">{{ row.is_warehouse_direct ? '仓库发起' : '车间发起' }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="140">
        <template #default="{ row }">
          <TitleCell
            :title="row.issueLabel ? `${row.productName} · ${row.issueLabel}` : row.productName"
            :note="row.specification"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn prop="color" label="颜色" min-width="88" show-overflow-tooltip />
      <ElTableColumn prop="material" label="材质" min-width="80" show-overflow-tooltip />
      <ElTableColumn label="车间" width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ row.workshop?.name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="领料人" width="72" show-overflow-tooltip>
        <template #default="{ row }">{{ row.recipient?.name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn prop="line_count" label="材料项" width="68" align="right" />
      <ElTableColumn label="领料时间" width="130">
        <template #default="{ row }">{{ formatDateTime(row.issue_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right" align="center">
        <template #default="{ row }">
          <ElButton
            size="small"
            type="primary"
            plain
            :data-task-number="row.production_task?.task_number"
            :data-status="row.status"
            @click.stop="open(row)"
          >
            查看
          </ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合当前条件的领料单' : '暂无车间领料单' }}</strong>
        <ElButton v-if="hasFilters && !hasPlanContext" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <DirectIssuePicker v-if="canIssueDirectly && directPicker" v-model="directPicker" class="direct-issue-picker" />
  </ListPage>
</template>

<style lang="scss">
@use '../issue-form/issue-dialog';
</style>
