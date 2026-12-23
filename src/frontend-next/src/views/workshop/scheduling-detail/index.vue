<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatDate } from '@/utils/format';
import { formatScheduleMoney } from '@/utils/scheduleExecution';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import ProductionTimeline from '@/components/productionScheduling/ProductionTimeline.vue';
import ExecutionOverview from './modules/execution-overview.vue';
import ProductTable from './modules/product-table.vue';
import { useScheduleDetail } from './use-schedule-detail';

const router = useRouter();
const {
  scheduleId,
  loading,
  errorMessage,
  schedule,
  activeProductId,
  activeProduct,
  activeExecution,
  executionSummary,
  executionLoading,
  executionError,
  isActive,
  canEdit,
  canVoid,
  voidDialogVisible,
  voidReason,
  voidReasonError,
  voiding,
  load,
  loadExecutionSummary,
  openVoidDialog,
  submitVoid
} = useScheduleDetail();

/** 金额由后端汇总，缺少任何一部分都显示“—”，不在这里拼 */
const totalText = (value?: string | null) => (executionLoading.value ? '加载中…' : formatScheduleMoney(value));

const facts = computed(() => {
  const current = schedule.value;
  if (!current) return [];
  const { source } = current;
  const totals = executionSummary.value?.totals;
  return [
    { label: '生产任务单号', value: source.task_number || '—' },
    { label: '排产计划号', value: current.schedule_number },
    { label: '计划开工日期', value: formatDate(source.planned_start_date) },
    { label: '计划完工日期', value: formatDate(source.planned_end_date) },
    { label: '交货日期', value: formatDate(source.delivery_date) },
    { label: '创建人', value: current.created_by.name },
    { label: '创建日期', value: formatDate(current.created_at) },
    { label: '报工总价（预计）', value: totalText(totals?.estimated_wage) },
    { label: '已报工金额', value: totalText(totals?.reported_amount) },
    { label: '可见关联外发计划金额', value: totalText(totals?.outsourcing_planned_amount) }
  ];
});

const productNote = computed(() => {
  const count = schedule.value?.products.length ?? 0;
  return count > 1 ? `共 ${count} 个产品，点选一行查看它的作业、外发和领料` : `共 ${count} 个产品`;
});
</script>

<template>
  <PageState :loading="loading" :error="errorMessage" error-title="排产计划加载失败" @retry="load">
    <section
      v-if="schedule"
      class="h-full flex-col gap-12px overflow-auto"
      aria-label="排产计划详情"
      data-testid="production-scheduling-detail"
    >
      <DetailHeader
        title="排产计划详情"
        :status="{ label: schedule.record_status_display, tone: isActive ? 'active' : 'neutral' }"
        :facts="facts"
      >
        <template #actions>
          <ElButton v-if="canVoid" @click="openVoidDialog">整单作废</ElButton>
          <ElButton v-if="canEdit" type="primary" @click="router.push(`/workshop/scheduling/${scheduleId}/edit`)">
            编辑排产
          </ElButton>
        </template>
      </DetailHeader>
      <ElAlert
        v-if="executionError"
        class="shrink-0"
        type="warning"
        :title="executionError"
        show-icon
        :closable="false"
      >
        <ElButton link type="primary" @click="loadExecutionSummary">重试关联信息</ElButton>
      </ElAlert>

      <PagePanel title="产品排产明细" :note="productNote" flush>
        <ProductTable
          v-model:active-id="activeProductId"
          :products="schedule.products"
          :production-task-id="schedule.production_task_id"
        />
      </PagePanel>
      <ExecutionOverview
        v-if="activeProduct"
        :key="activeProduct.id"
        :schedule-id="schedule.id"
        :production-task-id="schedule.production_task_id"
        :product-line-id="activeProduct.product_line_id"
        :summary="activeExecution"
        :loading="executionLoading"
        :failed="Boolean(executionError)"
        :active="isActive"
      />
      <ProductionTimeline class="timeline-panel" :schedule-id="schedule.id" :revision="schedule.version" />
    </section>

    <AppWindowDialog
      v-model="voidDialogVisible"
      title="整单作废"
      :width="520"
      :height="300"
      destroy-on-close
      :close-on-click-modal="!voiding"
      :close-on-press-escape="!voiding"
      :show-close="!voiding"
    >
      <p class="mb-12px">作废后该计划保留历史，可为同一生产任务单重新建立有效计划。</p>
      <ElInput
        v-model="voidReason"
        type="textarea"
        :rows="3"
        maxlength="200"
        show-word-limit
        placeholder="请输入作废原因"
        aria-label="作废原因"
        :disabled="voiding"
      />
      <span v-if="voidReasonError" class="mt-6px block text-12px text-danger" role="alert">{{ voidReasonError }}</span>
      <template #footer>
        <ElButton :disabled="voiding" @click="voidDialogVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="voiding" @click="submitVoid">确认作废</ElButton>
      </template>
    </AppWindowDialog>
  </PageState>
</template>

<style scoped lang="scss">
// 事件记录是共用旧组件，外框原来取自旧排产页面的全局样式
.timeline-panel {
  flex: none;
  margin: 0;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);

  :deep(> header) {
    border-bottom: 1px solid var(--erp-color-border);
  }

  :deep(> header h2) {
    font-size: 15px;
    font-weight: 600;
  }
}
</style>
