<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { materialAttributeFields } from '@/utils/materialAttributes';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import { mergedSpan } from '@/components/list/merged-span';
import type { PurchaseTrackingRow } from '@/types/purchaseTracking';
import PurchaseTrackingPolicyDialog from '../PurchaseTrackingPolicyDialog.vue';
import MaterialTooltip from '../modules/material-tooltip.vue';
import ActionLinks from './modules/action-links.vue';
import ArrivalColumns from './modules/arrival-columns.vue';
import CoverageColumns from './modules/coverage-columns.vue';
import { riskOptions } from './risk-options';
import { orderGroupKey, taskGroupKey } from './tracking-display';
import type { TrackingItem } from './tracking-display';
import { useTrackingAccess } from './use-tracking-access';
import { useTrackingActions } from './use-tracking-actions';
import { useTrackingList } from './use-tracking-list';
import { useTrackingQuery } from './use-tracking-query';

/** 采购跟踪（purchase-tracking）和采购提醒（purchase-alerts）共用本页，按路由名区分 */
const { canViewStandard, canViewPackaging, canView, canManagePolicy } = useTrackingAccess();
const state = useTrackingQuery({ canViewStandard, canViewPackaging });
const { mode, purchaseScope, taskId, rowKey, risk, includeHistory, currentPage, pageSize, hasFilter } = state;

const pageTitle = computed(
  () => (purchaseScope.value === 'PACKAGING' ? '包材' : '') + (mode.value === 'arrival' ? '采购跟踪' : '采购提醒')
);
const list = useTrackingList(state, canView, pageTitle);
const { arrivals, coverage, total, loading, errorMessage, tasks, optionsError, loadOptions } = list;
const { actionError, actionGroups, openAction } = useTrackingActions();

const policyVisible = ref(false);
const panel = ref<HTMLElement>();
const materialTooltip = ref<InstanceType<typeof MaterialTooltip>>();

const rows = computed(() => {
  const source: TrackingItem[] = mode.value === 'arrival' ? arrivals.value : coverage.value;
  return source.map(row => ({ ...row, id: row.row_key }));
});
const showColors = computed(() => rows.value.some(row => row.products?.length));

const emptyMessage = computed(() => {
  if (rowKey.value) return '当前定位记录不可见、已结束或状态已变化，请清除定位后查看当前清单。';
  if (hasFilter.value) return '当前筛选下暂无未完成记录';
  return mode.value === 'arrival' ? '暂无未到齐批次' : '暂无待采购物料';
});

/** ElTableColumn 的 row 没有类型，在模板里传给业务函数前标明 */
const asRow = (row: unknown) => row as PurchaseTrackingRow;

function rowClassName({ row }: { row: PurchaseTrackingRow }) {
  return row.row_key === rowKey.value ? 'is-located' : '';
}

function spanMethod({ column, rowIndex }: { column: { property?: string }; rowIndex: number }) {
  if (column.property === 'task_number') return mergedSpan<TrackingItem>(rows.value, rowIndex, taskGroupKey);
  if (column.property === 'supplier_name') return mergedSpan(arrivals.value, rowIndex, orderGroupKey);
  return undefined;
}

function hideMaterial() {
  materialTooltip.value?.hide();
}

function showMaterial(row: TrackingItem, cell: HTMLElement) {
  materialTooltip.value?.show(materialAttributeFields(row), cell);
}

/** 合并列对应多行材料，日期和状态列有各自的提示，只有材料和数量列显示属性 */
function enterCell(row: TrackingItem, _column: unknown, cell: HTMLElement) {
  if (cell.classList.contains('material-cell')) showMaterial(row, cell);
  else hideMaterial();
}

async function load() {
  hideMaterial();
  actionError.value = '';
  const shown = await list.load();
  if (!shown || !rowKey.value) return;
  await nextTick();
  panel.value?.querySelector('.is-located')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
}

watch([() => state.query.value, mode, canView], load, { immediate: true });
watch([canView, purchaseScope], loadOptions, { immediate: true });
watch([mode, canView, canManagePolicy], () => {
  policyVisible.value = false;
});
</script>

<template>
  <div v-if="!canView" class="h-full flex-col-center gap-8px">
    <h1 class="text-15px font-600">无权查看{{ pageTitle }}</h1>
    <p class="text-secondary">需要采购订单查看权限及对应任务的数据范围。</p>
  </div>
  <ListPage v-else :title="pageTitle">
    <template #actions>
      <ElButton
        v-if="mode === 'coverage' && canManagePolicy"
        data-testid="open-tracking-policy"
        @click="policyVisible = true"
      >
        提醒设置
      </ElButton>
      <ElButton :disabled="loading" data-testid="refresh-tracking" @click="load">刷新</ElButton>
    </template>

    <template #notice>
      <ElAlert v-if="optionsError" class="shrink-0" type="warning" :title="optionsError" :closable="false" show-icon>
        <ElButton link @click="loadOptions">重试选项</ElButton>
      </ElAlert>
      <ElAlert v-if="actionError" class="shrink-0" type="error" :title="actionError" :closable="false" show-icon />
      <div v-if="rowKey" class="flex-y-center shrink-0 gap-12px text-secondary" role="status">
        正在定位消息关联记录
        <ElButton link type="primary" data-testid="clear-tracking-location" @click="state.clearLocation">
          清除定位
        </ElButton>
      </div>
    </template>

    <template #filters>
      <ListFilters :label="`${pageTitle}筛选`" @search="load" @reset="state.resetFilters">
        <ElSelect
          v-if="canViewStandard && canViewPackaging"
          :model-value="purchaseScope ?? 'STANDARD'"
          aria-label="采购范围"
          @update:model-value="state.filterScope"
        >
          <ElOption label="普通采购" value="STANDARD" />
          <ElOption label="包材采购" value="PACKAGING" />
          <ElOption label="全部采购" value="ALL" />
        </ElSelect>
        <ElSelect
          :model-value="taskId"
          class="w-256px!"
          filterable
          clearable
          placeholder="生产订单：全部"
          aria-label="生产订单筛选"
          @update:model-value="state.filterTask"
        >
          <ElOption
            v-for="task in tasks"
            :key="task.id"
            :value="task.id"
            :label="[task.task_number, task.order_number].filter(Boolean).join(' · ')"
          />
        </ElSelect>
        <ElSelect
          :model-value="risk"
          class="w-200px!"
          clearable
          placeholder="提醒：全部"
          aria-label="提醒筛选"
          @update:model-value="state.filterRisk"
        >
          <ElOption
            v-for="option in riskOptions[mode]"
            :key="option.value"
            :value="option.value"
            :label="option.label"
          />
        </ElSelect>
        <ElCheckbox
          v-if="mode === 'coverage'"
          :model-value="includeHistory"
          @update:model-value="state.filterHistory(Boolean($event))"
        >
          包含历史记录
        </ElCheckbox>
      </ListFilters>
      <p class="px-20px pb-14px text-secondary">
        <template v-if="mode === 'arrival'">
          只列未到齐批次。管材提前5天、其他材料提前3天提醒。实收包含待检。按根收的管材，待检的根数先从未到数量里扣除，退货后再加回。
        </template>
        <template v-else>
          只列未采购或未买足的材料，紧急订单优先。BOM确认后超时未买足提醒；已排产按最晚采购日判断紧急程度，缺日期单独提示。已确认采购不代表到货或齐料。
        </template>
      </p>
    </template>

    <div ref="panel" class="tracking-table min-h-0 flex-col flex-1" @scroll.capture="hideMaterial">
      <ListTable
        :key="mode"
        :rows="rows"
        :total="total"
        :page="currentPage"
        :page-size="pageSize"
        :loading="loading"
        :error="errorMessage"
        :error-title="`${pageTitle}加载失败`"
        :row-class-name="rowClassName"
        :span-method="spanMethod"
        @cell-mouse-enter="enterCell"
        @cell-mouse-leave="hideMaterial"
        @retry="load"
        @update:page="state.changePage"
        @update:page-size="state.changePageSize"
      >
        <ElTableColumn v-if="purchaseScope === 'ALL'" label="采购范围" width="88" fixed="left">
          <template #default="{ row }">
            {{ row.purchase_scope === 'PACKAGING' ? '包材采购' : '普通采购' }}
          </template>
        </ElTableColumn>
        <ArrivalColumns
          v-if="mode === 'arrival'"
          :show-colors="showColors"
          @show-material="showMaterial"
          @hide-material="hideMaterial"
        />
        <CoverageColumns v-else :show-colors="showColors" @show-material="showMaterial" @hide-material="hideMaterial" />
        <ElTableColumn label="操作" width="84" fixed="right">
          <template #default="{ row }">
            <ActionLinks
              :groups="actionGroups(asRow(row))"
              :blocked-reason="row.action_blocked_reason"
              @open="openAction"
            />
          </template>
        </ElTableColumn>
        <template #empty>
          <strong class="text-ink font-600">{{ emptyMessage }}</strong>
          <span>{{ mode === 'arrival' ? '已到齐批次不会显示在这里。' : '已采购足量的物料不会显示在这里。' }}</span>
        </template>
      </ListTable>
    </div>

    <MaterialTooltip ref="materialTooltip" />
    <PurchaseTrackingPolicyDialog v-if="mode === 'coverage' && canManagePolicy" v-model="policyVisible" @saved="load" />
  </ListPage>
</template>

<style scoped lang="scss">
.tracking-table {
  :deep(.el-table__body .cell) {
    padding-block: 6px;
  }

  :deep(.is-located > td.el-table__cell) {
    background: var(--erp-color-selected);
  }

  // 提醒原因要完整看到，放不下就换行
  :deep(.status-tag) {
    height: auto;
    padding-block: 1px;
    white-space: normal;
  }

  :deep(.status-tag.is-urgent) {
    border-color: currentcolor;
    font-weight: 600;
  }
}
</style>
