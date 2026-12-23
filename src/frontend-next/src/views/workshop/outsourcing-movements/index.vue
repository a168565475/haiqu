<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { formatQuantity } from '@/utils/format';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { OutsourcingMovementRow } from '@/types/outsourcingMovements';
import { processLabels, useMovementList } from './use-movement-list';

const list = useMovementList();
const { rows, total, loading, error, draft, state, direction, process, load, search, reset } = list;

const dateLabel = computed(() => (direction.value === 'dispatch' ? '发出日期' : '入库日期'));
const processLabel = (row: OutsourcingMovementRow) => processLabels[row.process];
const sharedColor = (row: OutsourcingMovementRow) => ['共用', row.shared_color].filter(Boolean).join(' · ');

onMounted(load);
</script>

<template>
  <ListPage title="外协收发">
    <template #filters>
      <ListFilters label="筛选外协收发" @search="search" @reset="reset">
        <ElRadioGroup v-model="direction" aria-label="外协收发类型">
          <ElRadioButton value="dispatch">外协发出</ElRadioButton>
          <ElRadioButton value="receipt">外协入库</ElRadioButton>
        </ElRadioGroup>
        <ListSearch
          v-model="draft.task_number"
          class="w-224px!"
          label="生产任务单号"
          placeholder="输入生产任务单号"
          maxlength="50"
          @search="search"
        />
        <ElSelect v-model="process" class="w-144px!" aria-label="工序" :empty-values="[null, undefined]">
          <ElOption label="全部工序" value="" />
          <ElOption v-for="(label, value) in processLabels" :key="value" :label="label" :value="value" />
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
      error-title="外协收发加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="task_number" label="生产任务单号" min-width="136" fixed="left" show-overflow-tooltip />
      <ElTableColumn prop="business_date" :label="dateLabel" width="108" />
      <ElTableColumn label="外发单号 / 收发凭证号" min-width="156">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.order_number">{{ row.order_number || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.voucher_number">
            {{ row.voucher_number || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="工序" width="72">
        <template #default="{ row }">{{ processLabel(row) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="factory_name" label="加工点" min-width="140" show-overflow-tooltip />
      <ElTableColumn label="物品名称" min-width="180">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.item_name">{{ row.item_name || '—' }}</div>
          <StatusTag v-if="row.direct_transfer" tone="active" label="丝印点直送" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品颜色" min-width="132">
        <template #default="{ row }">
          <span v-if="row.shared_color !== undefined">{{ sharedColor(row) }}</span>
          <TaskColorSummary v-else :products="row.products" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="本次数量" min-width="112" align="right">
        <template #default="{ row }">{{ formatQuantity(row.quantity, row.unit) }}</template>
      </ElTableColumn>
      <template #empty><span class="text-secondary">暂无符合条件的记录</span></template>
    </ListTable>
  </ListPage>
</template>
