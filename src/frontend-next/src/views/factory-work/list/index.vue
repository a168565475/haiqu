<script setup lang="ts">
import { useMediaQuery } from '@vueuse/core';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { FactoryWork } from '@/types/factoryWork';
import { shanghaiDateTime } from '@/views/attendance/attendancePresentation';
import { workPriority, workStatus } from '@/views/tasks/factoryWorkPresentation';
import { workTone } from '../status-tone';
import WorkCards from './modules/work-cards.vue';
import { useWorkList } from './use-work-list';

const { items, loading, error, keyword, status, page, pageSize, filtered, visible, load, reset } = useWorkList();
/** 员工常用手机打开，窄屏改成一张张卡片 */
const narrow = useMediaQuery('(max-width: 760px)');

const priorityOf = (row: FactoryWork) => workPriority[row.priority];
const statusOf = (row: FactoryWork) => ({ tone: workTone[row.status], label: workStatus[row.status] });
</script>

<template>
  <ListPage title="我的工作">
    <template #filters>
      <ListFilters label="筛选工作" @search="load" @reset="reset">
        <ListSearch
          v-model="keyword"
          class="search"
          label="搜索生产任务单号、工作单号、标题或姓名"
          placeholder="搜索单号、标题、姓名"
          @search="load"
        />
        <ElSelect v-model="status" clearable placeholder="状态：全部" aria-label="工作状态">
          <ElOption v-for="(label, key) in workStatus" :key="key" :value="key" :label="label" />
          <ElOption value="OVERDUE" label="已逾期" />
        </ElSelect>
      </ListFilters>
    </template>

    <WorkCards
      v-if="narrow"
      v-model:page="page"
      :rows="visible"
      :total="filtered.length"
      :page-size="pageSize"
      :loading="loading"
      :error="error"
      @retry="load"
    />
    <ListTable
      v-else
      :key="page"
      v-model:page="page"
      v-model:page-size="pageSize"
      class="is-two-line"
      :rows="visible"
      :total="filtered.length"
      :loading="loading"
      :error="error"
      error-title="工作加载失败"
      @retry="load"
    >
      <ElTableColumn label="生产任务单号" min-width="130">
        <template #default="{ row }">{{ row.task_number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="工作事项" min-width="260">
        <template #default="{ row }">
          <span class="work-title">
            <CellLink :to="{ name: 'factory-work-detail', params: { id: row.id } }" :text="row.title" />
          </span>
          <small class="block text-12px text-secondary">{{ row.number }}</small>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="assignee" label="负责人" min-width="90" />
      <ElTableColumn prop="manager" label="安排人" min-width="90" />
      <ElTableColumn label="优先级" width="80">
        <template #default="{ row }">{{ priorityOf(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="截止时间" width="168">
        <template #default="{ row }">
          <span :class="{ 'text-danger': row.overdue }">{{ shanghaiDateTime(row.due_at) }}</span>
          <small v-if="row.overdue" class="block text-12px text-danger">已逾期</small>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="110">
        <template #default="{ row }"><StatusTag v-bind="statusOf(row)" /></template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ items.length ? '没有符合条件的工作' : '暂无工作安排' }}</strong>
        <ElButton v-if="items.length" @click="reset">清空筛选</ElButton>
        <ElButton v-else @click="load">刷新</ElButton>
      </template>
    </ListTable>
  </ListPage>
</template>
