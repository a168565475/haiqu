<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Plus } from '@element-plus/icons-vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import { useAuthStore } from '@/stores/auth';
import ListNotice from '../shared/list-notice.vue';
import NoAccess from '../shared/no-access.vue';
import AdjustmentDialog from '../shared/payables/adjustment-dialog.vue';
import HistoricalPanel from '../shared/payables/historical-panel.vue';
import ManualPanel from '../shared/payables/manual-panel.vue';
import OpeningPanel from '../shared/payables/opening-panel.vue';
import { usePanelSearch } from '../shared/payables/use-panel-search';
import StatusTabs from '../shared/status-tabs.vue';
import PayableTable from './modules/payable-table.vue';
import SelectionDialog from './modules/selection-dialog.vue';
import { statusLabels } from './payable-display';
import { usePayableSelection } from './use-payable-selection';
import { useWarehouseList } from './use-warehouse-list';

const sources = { warehouse: '仓库收货', manual: '手录记录', opening: '期初与调账', historical: '历史货款' };
type Source = keyof typeof sources;
type PanelSource = Exclude<Source, 'warehouse'>;

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const can = (action: 'view' | 'add' | 'change' | 'confirm') =>
  auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_purchasepayable`);

function requestedSource(): Source {
  const { source, manual_id: manualId, payable_id: payableId } = route.query;
  if (typeof payableId === 'string') return 'warehouse';
  if (typeof manualId === 'string') return 'manual';
  return typeof source === 'string' && source in sources ? (source as Source) : 'warehouse';
}
const source = ref<Source>(requestedSource());
watch(
  () => [route.query.source, route.query.manual_id, route.query.payable_id],
  () => {
    source.value = requestedSource();
  }
);

const warehouseMode = computed(() => source.value === 'warehouse');
const list = useWarehouseList(() => warehouseMode.value && can('view'));
const { rows, total, loading, error, draft, state, suppliers, materialSections, optionsError } = list;
const { selected, status, statusCounts, dates, filtered } = list;

const selection = usePayableSelection(can, list.load);
const { selectionDialog, openSelection } = selection;
useUnsavedChanges(selection.pendingContent);
const table = ref<InstanceType<typeof PayableTable>>();

const { searchDraft, searchApplied, applySearch, clearSearch } = usePanelSearch<PanelSource>([
  'manual',
  'opening',
  'historical'
]);
const searchHints: Record<PanelSource, { label: string; placeholder: string }> = {
  manual: { label: '查询手录应付', placeholder: '往来单位 / 原单号 / 任务单号' },
  opening: { label: '查询期初与调账', placeholder: '往来单位 / 单号 / 原因' },
  historical: { label: '查询历史货款', placeholder: '往来单位 / 任务单号 / 原单号' }
};
const panelSource = computed<PanelSource>(() => (source.value === 'warehouse' ? 'manual' : source.value));

/** 查询和重置按当前来源处理 */
function submitFilters() {
  if (warehouseMode.value) list.search();
  else applySearch(panelSource.value);
}
function resetFilters() {
  if (warehouseMode.value) list.reset();
  else clearSearch(panelSource.value);
}

const openingSubTab = ref<'opening' | 'adjustment'>('opening');
const manualPanel = ref<InstanceType<typeof ManualPanel>>();
const openingPanel = ref<InstanceType<typeof OpeningPanel>>();
const adjustmentOpen = ref(false);

watch(
  () => [route.query.payable_id, warehouseMode.value && can('view')],
  ([id, allowed]) => {
    if (typeof id === 'string' && allowed) openSelection([], id);
  },
  { immediate: true }
);
watch(selectionDialog, visible => {
  if (!visible && route.query.payable_id) router.replace({ query: { ...route.query, payable_id: undefined } });
});
</script>

<template>
  <NoAccess v-if="!can('view')" message="没有采购应付查看权限，请联系授权管理员。" />
  <ListPage v-else title="采购应付" @keydown.esc="selected = []">
    <template #actions>
      <ElButton
        v-if="warehouseMode"
        type="primary"
        plain
        :disabled="loading || !selected.length"
        @click="table?.openSelected()"
      >
        打开所选{{ selected.length ? `（${selected.length}）` : '' }}
      </ElButton>
      <template v-if="can('add')">
        <ElButton @click="adjustmentOpen = true">记调账/扣款</ElButton>
        <ElButton type="primary" :icon="Plus" @click="manualPanel?.begin()">财务手录</ElButton>
      </template>
    </template>
    <template #notice>
      <ListNotice
        v-if="warehouseMode"
        :message="optionsError && `供应商选项加载失败：${optionsError}`"
        @retry="list.loadOptions"
      />
    </template>
    <template #filters>
      <UnderlineTabs v-model="source" class="px-20px pt-12px" :items="sources" label="采购应付来源" />
      <ListFilters label="筛选采购应付" role="search" @search="submitFilters" @reset="resetFilters">
        <template v-if="warehouseMode">
          <ListSearch
            v-model="draft.q"
            label="搜索采购应付"
            placeholder="生产任务单号 / 物料 / 单号"
            @search="list.search"
          />
          <ElSelect
            v-model="draft.supplier"
            aria-label="供应商"
            placeholder="供应商：全部"
            clearable
            filterable
            :disabled="Boolean(optionsError)"
            @change="list.search"
          >
            <ElOption v-for="item in suppliers" :key="item.id" :value="item.id" :label="item.name || item.number" />
          </ElSelect>
          <ElSelect
            :model-value="draft.section"
            aria-label="材料分区"
            placeholder="分区：全部"
            clearable
            @update:model-value="list.selectMaterialSection($event ?? '')"
          >
            <ElOption v-for="item in materialSections" :key="item.key" :value="item.key" :label="item.label" />
          </ElSelect>
          <ElDatePicker
            v-model="dates"
            class="!w-260px !flex-none"
            aria-label="入库日期范围"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="入库开始"
            end-placeholder="入库结束"
            range-separator="至"
            @change="list.search"
          />
        </template>
        <template v-else>
          <ElSelect v-if="source === 'opening'" v-model="openingSubTab" aria-label="期初或调账类型">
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

    <template v-if="warehouseMode">
      <StatusTabs v-model="status" :items="statusLabels" :counts="statusCounts" :disabled="loading" label="应付状态" />
      <PayableTable
        ref="table"
        v-model:selected="selected"
        :rows="rows"
        :total="total"
        :page="state.page"
        :page-size="state.pageSize"
        :loading="loading"
        :error="error"
        :status="status"
        :filtered="filtered"
        @retry="list.load"
        @update:page="list.changePage"
        @update:page-size="list.changePageSize"
        @open="openSelection"
        @clear-filters="list.reset"
      />
    </template>
    <HistoricalPanel
      v-else-if="source === 'historical'"
      :query="searchApplied.historical"
      @clear-search="clearSearch('historical')"
    />
    <OpeningPanel
      v-else-if="source === 'opening'"
      ref="openingPanel"
      party-type="SUPPLIER"
      :query="searchApplied.opening"
      :sub-tab="openingSubTab"
      @clear-search="clearSearch('opening')"
    />
    <ManualPanel
      ref="manualPanel"
      :show-list="source === 'manual'"
      party-type="SUPPLIER"
      :query="searchApplied.manual"
      @clear-search="clearSearch('manual')"
    />
  </ListPage>

  <SelectionDialog :selection="selection" />
  <AdjustmentDialog
    v-if="adjustmentOpen"
    v-model="adjustmentOpen"
    party-type="SUPPLIER"
    @saved="openingPanel?.reload()"
  />
</template>
