<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { fetchSchedules } from '@/api/productionScheduling';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import ScheduleCompletionDialog from '@/components/productionScheduling/ScheduleCompletionDialog.vue';
import ScheduleListStageProgress from '@/components/productionScheduling/ScheduleListStageProgress.vue';
import { useAuthStore } from '@/stores/auth';
import type { ProductionSchedule } from '@/types/productionScheduling';
import OverallProgress from './modules/overall-progress.vue';
import ProductPopover from './modules/product-popover.vue';
import { useScheduleCompletion } from './use-schedule-completion';
import { useScheduleProgress } from './use-schedule-progress';

const newFilters = () => ({ search: '', created_range: [] as string[] });

const router = useRouter();
const auth = useAuthStore();
const canCreate = computed(
  () => auth.user?.is_superuser || auth.hasPermission('production_scheduling.add_productionschedule')
);

const list = useListPage<ProductionSchedule, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: ({ filters, page, pageSize }) =>
    fetchSchedules({
      page,
      page_size: pageSize,
      search: filters.search || undefined,
      created_from: filters.created_range[0] || undefined,
      created_to: filters.created_range[1] || undefined
    }),
  errorMessage: error =>
    apiErrorMessage(error, {
      forbidden: '当前账号没有查看排产计划的权限。',
      fallback: '排产列表加载失败，请稍后重试。'
    })
});
const { rows, total, loading, error, draft, state, load } = list;

const progress = useScheduleProgress(rows);
const { displayProgressBySchedule, progressLoadFailed } = progress;
const {
  preparingId,
  completionVisible,
  completionSubmitting,
  completionPreview,
  completionResult,
  completionUncertain,
  completionError,
  completionDisabledReason,
  completeRow,
  submitCompletion
} = useScheduleCompletion(progress, load);

const detailPath = (row: ProductionSchedule) => `/workshop/scheduling/${row.id}`;

function listMoney(value: string | null | undefined) {
  const amount = Number(value ?? undefined);
  return Number.isFinite(amount) ? amount.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) : '—';
}

/** 与 ScheduleListStageProgress 的七格顺序一致，名称只在表头写一次 */
const stageLabels = ['金工', '金工外发', '裁剪', '车缝', '裁剪外发', '装配', '出库'];

/** 不能完成时按钮变灰，悬停看原因 */
function completion(row: ProductionSchedule) {
  const reason = completionDisabledReason(row);
  return { reason, disabled: Boolean(reason) || Boolean(preparingId.value) || completionSubmitting.value };
}

onMounted(load);
</script>

<template>
  <ListPage class="scheduling-list" title="排产计划" data-testid="production-scheduling-list">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="router.push('/workshop/scheduling/new')">
        新增排产
      </ElButton>
    </template>

    <template #filters>
      <ListFilters label="筛选排产计划" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.search"
          label="搜索排产单号、生产任务单号、产品"
          placeholder="搜索单号、产品"
          @search="list.search"
        />
        <div class="flex-y-center gap-12px">
          <span class="text-secondary">创建日期</span>
          <ElDatePicker
            v-model="draft.created_range"
            class="w-248px!"
            type="daterange"
            value-format="YYYY-MM-DD"
            aria-label="创建日期"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            @change="list.search"
          />
        </div>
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
      error-title="排产计划加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="生产任务单 / 排产单" min-width="146" fixed="left">
        <template #default="{ row }">
          <CellLink :to="detailPath(row)" :text="row.source.task_number || '—'" />
          <span class="block ellipsis-text text-12px text-secondary" :title="row.schedule_number">
            {{ row.schedule_number }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="126">
        <template #default="{ row }"><ProductPopover :schedule="row" /></template>
      </ElTableColumn>
      <ElTableColumn label="计划日期" width="118">
        <template #default="{ row }">
          <div class="text-12px leading-18px tabular-nums">
            <div>
              <span class="text-secondary">开始</span>
              {{ row.source.planned_start_date || '—' }}
            </div>
            <div>
              <span class="text-secondary">交货</span>
              {{ row.source.delivery_date || '—' }}
            </div>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="总进度" width="66">
        <template #default="{ row }">
          <OverallProgress
            :percentage="displayProgressBySchedule[row.id]?.overall_percentage ?? null"
            :failed="progressLoadFailed"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn min-width="362">
        <template #header>
          <div class="stage-header" data-stage-header>
            <span v-for="label in stageLabels" :key="label">{{ label }}</span>
          </div>
        </template>
        <template #default="{ row }">
          <ScheduleListStageProgress
            :schedule="row"
            :progress="displayProgressBySchedule[row.id]"
            :failed="progressLoadFailed"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="总工价" width="70" align="right">
        <template #default="{ row }">{{ listMoney(row.list_amounts?.estimated_wage) }}</template>
      </ElTableColumn>
      <ElTableColumn label="报工总额" width="76" align="right">
        <template #default="{ row }">{{ listMoney(row.list_amounts?.reported_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="工厂跟单" width="76" show-overflow-tooltip>
        <template #default="{ row }">{{ row.factory_follower_names?.join('、') || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="146" fixed="right" align="center">
        <template #default="{ row }">
          <div class="flex-x-center gap-8px">
            <ElButton size="small" type="primary" plain @click="router.push(detailPath(row))">查看</ElButton>
            <ElButton
              size="small"
              type="success"
              plain
              :disabled="completion(row).disabled"
              :title="completion(row).reason"
              @click="completeRow(row)"
            >
              完成订单
            </ElButton>
          </div>
        </template>
      </ElTableColumn>
      <template #empty>暂无排产计划</template>
    </ListTable>

    <ScheduleCompletionDialog
      v-model="completionVisible"
      :preview="completionPreview"
      :submitting="completionSubmitting"
      :result="completionResult"
      :error="completionError"
      :uncertain="completionUncertain"
      @confirm="submitCompletion"
    />
  </ListPage>
</template>

<style scoped lang="scss">
/* 工序进度：共用组件画的是圆圈连线，这里改成一排彩色标签，名称移到表头，悬停明细不变 */
.stage-header,
.scheduling-list :deep(.schedule-stage-flow) {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
  max-width: 460px;
  padding: 0;
}

.stage-header {
  font-size: 12px;
  text-align: center;
  white-space: nowrap;

  span {
    margin: 0 -6px;
  }
}

.scheduling-list :deep(.schedule-stage-flow) {
  .schedule-stage::before,
  .schedule-stage-label {
    display: none;
  }

  .schedule-stage-ring {
    width: 100%;
    height: 28px;
    border-radius: 6px;
    color: color-mix(in srgb, var(--stage-color) 55%, var(--erp-color-text-primary));
    background: color-mix(in srgb, var(--stage-color) 16%, transparent);
    font-size: 12px;
    font-weight: 600;

    svg {
      display: none;
    }
  }

  .schedule-stage-trigger:hover .schedule-stage-ring {
    background: color-mix(in srgb, var(--stage-color) 28%, transparent);
  }

  /* 没有外发：只留淡底，不抢眼 */
  .schedule-outsourcing-ring.is-empty {
    background: var(--erp-color-neutral-hover);

    &::after {
      color: var(--erp-color-text-disabled);
      font-weight: 400;
      content: '—';
    }
  }
}
</style>

<style lang="scss">
// 完成订单窗口的表格边框用到旧前端才有的颜色变量，挂在 body 下，只能写成全局样式
.schedule-completion {
  --erp-table-frame-border: var(--erp-color-border);
}
</style>
