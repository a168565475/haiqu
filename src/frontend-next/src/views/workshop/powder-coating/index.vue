<script setup lang="ts">
import { onMounted } from 'vue';
import { formatQuantity } from '@/utils/format';
import DeliveryReminderFilters from '@/components/common/DeliveryReminderFilters.vue';
import DeliveryStatusTag from '@/components/common/DeliveryStatusTag.vue';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { PowderCoatingDirection, PowderCoatingRow } from '@/types/powderCoating';
import { tabs, useCoatingList } from './use-coating-list';

const list = useCoatingList();
const { rows, total, loading, error, draft, state, load, search } = list;
const { direction, activeTab, emptyText, followUp, selectTab, reset } = list;

const originalOrder = (row: PowderCoatingRow) => ({
  name: 'workshop-outsourcing-tube-detail',
  params: { id: row.order_id }
});

onMounted(load);
</script>

<template>
  <ListPage title="喷塑收发">
    <template #filters>
      <ListFilters label="筛选喷塑收发" @search="search" @reset="reset">
        <ElRadioGroup
          :model-value="direction"
          aria-label="喷塑收发类型"
          @update:model-value="selectTab($event as PowderCoatingDirection)"
        >
          <ElRadioButton v-for="(tab, key) in tabs" :key="key" :value="key">{{ tab.label }}</ElRadioButton>
        </ElRadioGroup>
        <ListSearch
          v-model="draft.task_number"
          class="w-224px!"
          label="生产任务单号"
          placeholder="输入生产任务单号"
          maxlength="50"
          @search="search"
        />
        <DeliveryReminderFilters
          v-model:follow-up="followUp"
          v-model:owner="draft.owner"
          owner-label="喷塑厂"
          @apply="search"
        />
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
      error-title="喷塑收发加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="task_number" label="生产任务单号" min-width="132" fixed="left" show-overflow-tooltip />
      <ElTableColumn prop="business_date" :label="activeTab.date" width="106" />
      <ElTableColumn label="收发凭证号" min-width="140">
        <template #default="{ row }">
          <CellLink :to="originalOrder(row)" :text="row.voucher_number" target="_blank" rel="noopener" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="交期状态 / 约定回厂日" width="160">
        <template #default="{ row }">
          <DeliveryStatusTag :reminder="row.reminder" />
          <div class="text-12px text-secondary">{{ row.expected_return_date || '—' }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="factory_name" label="喷塑厂" min-width="136" show-overflow-tooltip />
      <ElTableColumn label="管件名称 / 规格" min-width="140">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.part_name">{{ row.part_name || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.specification">
            {{ row.specification || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品颜色" min-width="116">
        <template #default="{ row }"><TaskColorSummary :products="row.products" /></template>
      </ElTableColumn>
      <ElTableColumn label="喷塑颜色" min-width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ row.spray_color || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn :label="activeTab.quantity" min-width="112" align="right">
        <template #default="{ row }">{{ formatQuantity(row.quantity, row.unit) }}</template>
      </ElTableColumn>
      <template #empty>
        <span class="text-secondary">{{ emptyText }}</span>
      </template>
    </ListTable>
  </ListPage>
</template>
