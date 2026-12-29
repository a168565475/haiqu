<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { fetchWageSchemes } from '@/api/workshopReporting';
import { usePageActive } from '@/composables/usePageActive';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import { formatWageMoney } from '@/utils/wageMoney';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import { useAuthStore } from '@/stores/auth';
import type { WageScheme } from '@/types/workshopReporting';
import DocGuideEntry from '@/components/guide/doc-guide-entry.vue';
import { guideState } from '@/components/guide/guide-start';
import GuideEntry from '../guide/guide-entry.vue';
import WageSchemeDetailDialog from '../wage-schemes/WageSchemeDetailDialog.vue';
import SchemeFilters from './modules/scheme-filters.vue';
import { craftNames, schemeType, wageListError, wageStatusText, wageStatusTone } from './scheme-display';
import { changeGuide, returnedGuide } from './returned-docs';
import { buildSchemeQuery, newSchemeFilters, orderingOptions } from './scheme-query';
import type { SchemeFilters as SchemeFilterValues, SchemeOrdering } from './scheme-query';
import { useWorkshopOptions } from './use-workshop-options';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const pageActive = usePageActive();

const allowed = (permission: string) =>
  Boolean(auth.user?.is_superuser) || auth.hasPermission(`workshop_reporting.${permission}`);
const canSubmit = computed(() => allowed('submit_wagescheme'));
const canCreate = computed(() => allowed('add_wagescheme') && canSubmit.value);
const canChange = computed(() => allowed('change_wagescheme'));

const list = useListPage<WageScheme, SchemeFilterValues, SchemeOrdering>({
  filters: newSchemeFilters,
  ordering: '-updated_at',
  fetch: state => fetchWageSchemes(buildSchemeQuery(state)),
  errorMessage: wageListError,
  refreshOnReturn: true
});
const { rows, total, loading, error, draft, state, hasFilters } = list;
const { workshopOptions, filterOptionsLoading, filterOptionsFailed, loadFilterOptions } = useWorkshopOptions();

/** 详情窗口由地址栏的 detail 决定，别的页面可以带着它直接打开 */
const detailSchemeId = computed(() => (typeof route.query.detail === 'string' ? route.query.detail : null));
const detailVisible = computed({
  get: () => Boolean(detailSchemeId.value),
  set: value => {
    if (!value) closeDetail();
  }
});

function openDetail(schemeId: string) {
  router.replace({ query: { ...route.query, detail: schemeId } });
}

function closeDetail() {
  // 本页在后台页签时，地址栏属于别的页面
  if (!pageActive.value || !route.query.detail) return;
  const { detail: _detail, ...query } = route.query;
  router.replace({ query });
}

const productNote = ({ product }: WageScheme) => [product.number, product.specification].filter(Boolean).join(' · ');

function canProcess(row: WageScheme) {
  if (row.can_decide || row.can_withdraw) return true;
  return ['DRAFT', 'RETURNED'].includes(row.status) && canSubmit.value;
}

function openScheme(name: 'wage-scheme-detail' | 'wage-scheme-change', row: WageScheme) {
  router.push({ name, params: { schemeId: row.id } });
}

onMounted(() => {
  loadFilterOptions();
  list.load();
});
</script>

<template>
  <ListPage title="工价方案">
    <template #actions>
      <ElSelect
        :model-value="state.ordering"
        class="w-124px!"
        data-testid="wage-ordering"
        aria-label="列表排序"
        @change="list.changeOrdering"
      >
        <ElOption v-for="item in orderingOptions" :key="item.value" v-bind="item" />
      </ElSelect>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <GuideEntry v-if="canCreate" :topics="['wage']" />
      <DocGuideEntry
        v-if="canChange && canSubmit"
        :guides="[returnedGuide, changeGuide]"
        @pick="router.push({ name: 'wage-scheme-change', params: { schemeId: $event }, state: guideState })"
      />
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="router.push({ name: 'wage-scheme-new' })">
        新增工价方案
      </ElButton>
    </template>

    <template v-if="filterOptionsFailed" #notice>
      <ElAlert
        class="shrink-0"
        type="warning"
        show-icon
        :closable="false"
        title="车间筛选选项加载失败，列表仍可正常查看。"
      >
        <ElButton link type="primary" @click="loadFilterOptions">重试</ElButton>
      </ElAlert>
    </template>

    <template #filters>
      <SchemeFilters
        v-model="draft"
        :workshops="workshopOptions"
        :workshops-loading="filterOptionsLoading"
        @search="list.search"
        @reset="list.reset"
      />
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="工价方案加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="生产任务单号" min-width="124" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-500">{{ row.production_task.task_number }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="scheme_number" label="方案编号" min-width="136" show-overflow-tooltip />
      <ElTableColumn label="产品名称" min-width="150">
        <template #default="{ row }"><TitleCell :title="row.product.name" :note="productNote(row)" /></template>
      </ElTableColumn>
      <ElTableColumn prop="workshop.name" label="所属车间" min-width="84" show-overflow-tooltip />
      <ElTableColumn label="所属工艺" min-width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ craftNames(row) || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="类型" width="60">
        <template #default="{ row }">{{ schemeType(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="工价合计" width="88" align="right" class-name="wage-money">
        <template #default="{ row }">{{ formatWageMoney(row.declared_total) }}</template>
      </ElTableColumn>
      <ElTableColumn label="金额合计" width="96" align="right" class-name="wage-money">
        <template #default="{ row }">{{ formatWageMoney(row.estimated_total) }}</template>
      </ElTableColumn>
      <ElTableColumn label="审批状态" width="96">
        <template #default="{ row }">
          <StatusTag :label="wageStatusText(row)" :tone="wageStatusTone[(row as WageScheme).status]" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="更新时间" width="130">
        <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="128" fixed="right">
        <template #default="{ row }">
          <div class="flex gap-8px">
            <ElButton size="small" type="primary" plain @click="openDetail(row.id)">查看</ElButton>
            <ElButton
              v-if="canProcess(row)"
              size="small"
              type="primary"
              plain
              :data-task-number="row.production_task.task_number"
              :data-status="row.status"
              @click="openScheme('wage-scheme-detail', row)"
            >
              处理
            </ElButton>
            <ElButton
              v-if="row.can_create_change && canChange && canSubmit"
              size="small"
              type="primary"
              plain
              @click="openScheme('wage-scheme-change', row)"
            >
              变更
            </ElButton>
          </div>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合当前条件的工价方案' : '暂无工价方案' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <WageSchemeDetailDialog v-model="detailVisible" :scheme-id="detailSchemeId" />
  </ListPage>
</template>
