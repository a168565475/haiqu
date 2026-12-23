<script setup lang="ts">
import { onMounted } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import DeliveryReminderFilters from '@/components/common/DeliveryReminderFilters.vue';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { PurchasePlanCategory, PurchasePlanRow } from '@/types/purchasePlans';
import PlanDetail from './modules/plan-detail.vue';
import ReminderCell from './modules/reminder-cell.vue';
import { formatAmount, formatAmounts } from './plan-display';
import { usePlanDetail } from './use-plan-detail';
import { usePlanList } from './use-plan-list';

const { expandedKeys, detail, detailError, closeDetail, expandRow } = usePlanDetail();
const list = usePlanList(closeDetail);
const { rows, total, loading, error, draft, state, category, followUp, load, search, reset, selectTab } = list;

const asRow = (row: unknown) => row as PurchasePlanRow;

onMounted(load);
</script>

<template>
  <ListPage title="采购计划表">
    <template #filters>
      <ListFilters label="采购计划筛选" @search="search" @reset="reset">
        <ElRadioGroup
          :model-value="category"
          aria-label="采购计划分类"
          @update:model-value="selectTab($event as PurchasePlanCategory)"
        >
          <ElRadioButton value="TUBE">管材</ElRadioButton>
          <ElRadioButton value="FABRIC">布面</ElRadioButton>
        </ElRadioGroup>
        <ListSearch
          v-model="draft.task_number"
          label="生产任务单号"
          placeholder="生产任务单号"
          maxlength="50"
          @search="search"
        />
        <ListSearch
          v-model="draft.q"
          label="材料名称或规格"
          placeholder="材料名称或规格"
          maxlength="200"
          @search="search"
        />
        <DeliveryReminderFilters v-model:follow-up="followUp" v-model:owner="draft.owner" @apply="search" />
      </ListFilters>
    </template>

    <ListTable
      :key="category"
      class="is-two-line"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="采购计划表加载失败"
      :expand-row-keys="expandedKeys"
      @expand-change="(row: PurchasePlanRow, openRows: PurchasePlanRow[]) => expandRow(row, openRows, category)"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn type="expand" label="批次" width="56" fixed="left">
        <template #default="{ row }">
          <PlanDetail
            :detail="detail?.id === row.id ? detail : null"
            :error="detailError"
            @retry="expandRow(asRow(row), [asRow(row)], category)"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn prop="task_number" label="生产任务单号" fixed="left" width="124" show-overflow-tooltip />
      <ElTableColumn label="交期状态 / 欠量" width="120">
        <template #default="{ row }"><ReminderCell :reminder="row.reminder" /></template>
      </ElTableColumn>
      <ElTableColumn label="产品 / 颜色" min-width="120">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.product_name">{{ row.product_name }}</div>
          <TaskColorSummary class="text-secondary" :products="row.products" quantity-label="需购数量" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="任务数量" min-width="84" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ formatAmounts(row.task_quantities) || row.task_quantity }}</template>
      </ElTableColumn>
      <ElTableColumn :label="category === 'TUBE' ? '配件 / 规格' : '材料 / 规格'" min-width="140">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.name">{{ row.name }}</div>
          <div class="ellipsis-text text-secondary" :title="row.specification">{{ row.specification }}</div>
        </template>
      </ElTableColumn>
      <template v-if="category === 'TUBE'">
        <ElTableColumn prop="thickness" label="厚度" width="64" show-overflow-tooltip />
        <ElTableColumn prop="cutting_length" label="管段长度（mm）" width="118" show-overflow-tooltip />
        <ElTableColumn label="原料定尺（米）" width="108" show-overflow-tooltip>
          <template #default="{ row }">{{ compactDecimal(row.raw_length, '') }}</template>
        </ElTableColumn>
        <ElTableColumn prop="hardness" label="硬度" width="60" show-overflow-tooltip />
      </template>
      <template v-else>
        <ElTableColumn prop="coating" label="涂层" min-width="76" show-overflow-tooltip />
        <ElTableColumn prop="fabric_width" label="门幅" min-width="76" show-overflow-tooltip />
        <ElTableColumn prop="fabric_color" label="BOM 颜色" min-width="90" show-overflow-tooltip />
      </template>
      <ElTableColumn label="需购数量" min-width="88" align="right">
        <template #default="{ row }">{{ formatAmount(row.required) }}</template>
      </ElTableColumn>
      <ElTableColumn label="实际已采购" min-width="92" align="right">
        <template #default="{ row }">{{ formatAmounts(row.ordered) }}</template>
      </ElTableColumn>
      <ElTableColumn label="待采购" min-width="84" align="right">
        <template #default="{ row }">
          <span class="font-500">{{ formatAmount(row.unpurchased) || '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="实际已回厂" min-width="92" align="right">
        <template #default="{ row }">{{ formatAmounts(row.received) }}</template>
      </ElTableColumn>
      <ElTableColumn label="待回厂" min-width="84" align="right">
        <template #default="{ row }">
          <span class="font-500">{{ formatAmounts(row.outstanding) || '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="progress" label="采购到货" min-width="92" show-overflow-tooltip />
      <template #empty><span class="text-secondary">暂无符合条件的采购需求</span></template>
    </ListTable>
  </ListPage>
</template>
