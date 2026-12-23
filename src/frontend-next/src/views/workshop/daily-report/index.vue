<script setup lang="ts">
import { Search } from '@element-plus/icons-vue';
import ListPage from '@/components/list/list-page.vue';
import DailyTable from './modules/daily-table.vue';
import DailyTabs from './modules/daily-tabs.vue';
import { useDailyPage } from './use-daily-page';

const { canRead, active, date, search, taskNumber, applySearch, select } = useDailyPage();
</script>

<template>
  <ListPage title="车间日报">
    <template #filters>
      <div class="flex flex-wrap items-center gap-x-24px px-20px py-12px">
        <DailyTabs :active="active.key" :can-read="canRead" @select="select" />
        <div class="ml-auto flex-y-center gap-12px" role="group" aria-label="筛选车间日报">
          <ElDatePicker
            v-model="date"
            class="w-144px!"
            type="date"
            value-format="YYYY-MM-DD"
            aria-label="日报日期"
            :clearable="false"
          />
          <ElInput
            v-model="search"
            class="w-224px!"
            aria-label="生产任务单号"
            maxlength="50"
            placeholder="搜索生产任务单号"
            :prefix-icon="Search"
            clearable
            @keydown.enter="applySearch"
          />
        </div>
      </div>
    </template>
    <div
      id="workshop-daily-content"
      class="daily-content"
      role="tabpanel"
      :aria-labelledby="`workshop-daily-tab-${active.key}`"
    >
      <div class="daily-tables" :class="{ 'is-pair': active.tables.length > 1 }">
        <DailyTable
          v-for="report in active.tables"
          :key="report"
          :report="report"
          :date="date"
          :task-number="taskNumber"
        />
      </div>
    </div>
  </ListPage>
</template>

<style scoped lang="scss">
.daily-content {
  min-height: 0;
  flex: 1;
  overflow: auto;
  container-type: inline-size;
}

.daily-tables {
  display: grid;
  height: 100%;
  min-height: 240px;
}

// 缝纫有两张表：左右并排，放不下时上下各占一半
.is-pair {
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);

  > :last-child {
    border-left: 1px solid var(--erp-color-border);
  }
}

@container (width < 1240px) {
  .is-pair {
    min-height: 520px;
    grid-template-rows: repeat(2, minmax(0, 1fr));
    grid-template-columns: minmax(0, 1fr);

    > :last-child {
      border-top: 1px solid var(--erp-color-border);
      border-left: 0;
    }
  }
}
</style>
