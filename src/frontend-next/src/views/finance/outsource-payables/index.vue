<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Plus } from '@element-plus/icons-vue';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import { useAuthStore } from '@/stores/auth';
import { outsourcePayableSources, outsourcePayableStatuses } from '@/types/financeOutsourcePayables';
import NoAccess from '../shared/no-access.vue';
import AdjustmentDialog from '../shared/payables/adjustment-dialog.vue';
import HistoricalPanel from '../shared/payables/historical-panel.vue';
import ManualPanel from '../shared/payables/manual-panel.vue';
import OpeningPanel from '../shared/payables/opening-panel.vue';
import { usePanelSearch } from '../shared/payables/use-panel-search';
import StatusTabs from '../shared/status-tabs.vue';
import DetailDialog from './modules/detail-dialog.vue';
import PayableTable from './modules/payable-table.vue';
import { useBusinessList } from './use-business-list';

const sourceTabs = { business: '外发业务单', manual: '手录记录', opening: '期初与调账', historical: '历史货款' };
type SourceTab = keyof typeof sourceTabs;
type PanelSource = Exclude<SourceTab, 'business'>;

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const has = (code: string) => auth.user?.is_superuser === true || auth.hasPermission(code);
const canView = computed(() => has('finance.view_outsourcepayable'));
const canAddManual = computed(() => has('finance.add_purchasepayable'));

const sourceTab = ref<SourceTab>(route.query.source === 'opening' ? 'opening' : 'business');
const list = useBusinessList(() => canView.value && sourceTab.value === 'business');
const { rows, total, loading, error, draft, state, status, statusCounts, filtered } = list;

const { searchDraft, searchApplied, applySearch, clearSearch } = usePanelSearch<PanelSource>([
  'manual',
  'opening',
  'historical'
]);
const searchHints: Record<PanelSource, { label: string; placeholder: string }> = {
  manual: { label: '查询手录应付', placeholder: '加工厂 / 原单号 / 任务单号' },
  opening: { label: '查询期初与调账', placeholder: '加工厂 / 单号 / 原因' },
  historical: { label: '查询历史货款', placeholder: '加工厂 / 任务单号 / 原单号' }
};
const panelSource = computed<PanelSource>(() => (sourceTab.value === 'business' ? 'manual' : sourceTab.value));

/** 查询和重置按当前来源处理 */
function submitFilters(reset = false) {
  if (sourceTab.value === 'business') return reset ? list.reset() : list.search();
  return reset ? clearSearch(panelSource.value) : applySearch(panelSource.value);
}

const openingSubTab = ref<'opening' | 'adjustment'>('opening');
const manualPanel = ref<InstanceType<typeof ManualPanel>>();
const openingPanel = ref<InstanceType<typeof OpeningPanel>>();
const adjustmentOpen = ref(false);

const detailId = computed(() => (typeof route.query.payable_id === 'string' ? route.query.payable_id : ''));
function openDetail(id?: string) {
  router.replace({ query: { ...route.query, payable_id: id } });
}
</script>

<template>
  <NoAccess v-if="!canView" message="没有外发应付查看权限，请联系授权管理员。" />
  <ListPage v-else title="外发应付">
    <template v-if="canAddManual" #actions>
      <ElButton @click="adjustmentOpen = true">记调账/扣款</ElButton>
      <ElButton type="primary" :icon="Plus" @click="manualPanel?.begin()">财务手录</ElButton>
    </template>
    <template #filters>
      <UnderlineTabs v-model="sourceTab" class="px-20px pt-12px" :items="sourceTabs" label="外发应付来源" />
      <ListFilters label="筛选外发应付" role="search" @search="submitFilters()" @reset="submitFilters(true)">
        <template v-if="sourceTab === 'business'">
          <ListSearch
            v-model="draft.q"
            label="搜索外发应付"
            placeholder="生产任务单号 / 加工厂 / 单号"
            @search="list.search"
          />
          <ElSelect
            v-model="draft.source_kind"
            aria-label="应付来源"
            placeholder="来源：全部"
            clearable
            @change="list.search"
          >
            <ElOption v-for="(label, key) in outsourcePayableSources" :key="key" :label="label" :value="key" />
          </ElSelect>
          <ElDatePicker
            v-model="draft.month"
            class="!w-144px"
            aria-label="归属月份"
            type="month"
            placeholder="归属月份"
            value-format="YYYY-MM"
            clearable
            @change="list.search"
          />
        </template>
        <template v-else>
          <ElSelect v-if="sourceTab === 'opening'" v-model="openingSubTab" aria-label="期初或调账类型">
            <ElOption value="opening" label="期初欠款 / 预付" />
            <ElOption value="adjustment" label="月结调账 / 扣款" />
          </ElSelect>
          <ListSearch
            v-model="searchDraft[panelSource]"
            v-bind="searchHints[panelSource]"
            @search="applySearch(panelSource)"
          />
        </template>
      </ListFilters>
    </template>

    <template v-if="sourceTab === 'business'">
      <StatusTabs v-model="status" :items="outsourcePayableStatuses" :counts="statusCounts" label="应付状态" />
      <PayableTable
        :rows="rows"
        :total="total"
        :page="state.page"
        :page-size="state.pageSize"
        :loading="loading"
        :error="error"
        :filtered="filtered"
        @retry="list.load"
        @update:page="list.changePage"
        @update:page-size="list.changePageSize"
        @open="openDetail"
        @clear-filters="list.reset"
        @show-history="sourceTab = 'historical'"
      />
    </template>
    <HistoricalPanel
      v-else-if="sourceTab === 'historical'"
      factories-only
      :query="searchApplied.historical"
      @clear-search="clearSearch('historical')"
    />
    <OpeningPanel
      v-else-if="sourceTab === 'opening'"
      ref="openingPanel"
      party-type="FACTORY"
      :query="searchApplied.opening"
      :sub-tab="openingSubTab"
      @clear-search="clearSearch('opening')"
    />
    <ManualPanel
      ref="manualPanel"
      :show-list="sourceTab === 'manual'"
      party-type="FACTORY"
      :query="searchApplied.manual"
      @clear-search="clearSearch('manual')"
    />
  </ListPage>

  <DetailDialog
    v-if="canView && detailId"
    :id="detailId"
    :key="detailId"
    @close="openDetail()"
    @updated="list.load"
    @open-record="openDetail"
  />
  <AdjustmentDialog
    v-if="adjustmentOpen"
    v-model="adjustmentOpen"
    party-type="FACTORY"
    @saved="openingPanel?.reload()"
  />
</template>
