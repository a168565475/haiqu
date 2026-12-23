<script setup lang="ts">
import { onMounted } from 'vue';
import { PAGE_SIZES } from '@/hooks/use-list-page';
import PageState from '@/components/page/page-state.vue';
import WorkReportDeleteDialog from '@/components/workshop/WorkReportDeleteDialog.vue';
import ReportCard from './modules/report-card.vue';
import { useReportDay } from './use-report-day';

const {
  productionDate,
  scheduleProductId,
  reports,
  loading,
  page,
  pageSize,
  total,
  errorMessage,
  canEdit,
  deleteOpen,
  deletingReport,
  load,
  changePage,
  changePageSize,
  openDelete,
  deleted,
  editReport,
  back
} = useReportDay();

onMounted(load);
</script>

<template>
  <section class="h-full min-h-0 flex-col gap-12px" data-testid="work-report-day-detail">
    <header class="min-h-32px flex-y-center shrink-0 gap-12px">
      <h1 class="text-20px font-600 leading-28px">{{ productionDate }} 报工明细</h1>
      <span class="text-secondary">
        <template v-if="scheduleProductId">已按当前作业计划筛选，</template>
        工价为保存时的价格
      </span>
      <ElButton class="ml-auto" @click="back">返回汇总</ElButton>
    </header>
    <div class="min-h-0 flex-1">
      <PageState :loading="loading" :error="errorMessage" error-title="当日报工加载失败" @retry="load">
        <div class="h-full flex-col gap-12px overflow-auto">
          <ReportCard
            v-for="report in reports"
            :key="report.id"
            class="shrink-0"
            :report="report"
            :can-edit="Boolean(canEdit)"
            @edit="editReport(report)"
            @remove="openDelete(report)"
          />
          <p v-if="!loading && !reports.length" class="py-60px text-center text-secondary">当日暂无报工明细</p>
        </div>
      </PageState>
    </div>
    <footer
      class="h-44px flex-y-center shrink-0 justify-between border-1 border-line rounded-8px border-solid bg-surface px-16px"
    >
      <span class="text-secondary">共 {{ total }} 次保存</span>
      <ElPagination
        :current-page="page"
        :page-size="pageSize"
        :page-sizes="PAGE_SIZES"
        :total="total"
        layout="sizes, prev, pager, next"
        @update:current-page="changePage"
        @update:page-size="changePageSize"
      />
    </footer>
    <WorkReportDeleteDialog v-model="deleteOpen" :report="deletingReport" @deleted="deleted" />
  </section>
</template>
