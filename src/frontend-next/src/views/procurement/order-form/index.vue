<script setup lang="ts">
import { computed } from 'vue';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import { provideOrderForm } from './form-context';
import FinalReviewDialog from './modules/final-review-dialog.vue';
import FormSteps from './modules/form-steps.vue';
import LineTable from './modules/line-table.vue';
import LineToolbar from './modules/line-toolbar.vue';
import SourcePanel from './modules/source-panel.vue';
import SummaryBar from './modules/summary-bar.vue';
import { useOrderForm } from './use-order-form';

/** 打样采购：选打样单，填明细，弹窗核对后确认。生产任务单的料在采购单页面买 */
const page = useOrderForm();
provideOrderForm(page);
const {
  setFormPage,
  canAdd,
  isDetailStep,
  saving,
  loadError,
  sourceError,
  sourceLoading,
  selectedSample,
  canContinue,
  finalReview,
  detailFullscreen,
  initializePage,
  goToDetails,
  confirmPurchase,
  back
} = page;

const title = computed(() => (isDetailStep.value ? '填写打样采购' : '新建打样采购'));
const facts = computed(() => {
  if (!isDetailStep.value) return [];
  return [
    { label: '打样单', value: selectedSample.value?.source_number },
    { label: '客户', value: selectedSample.value?.customer_name },
    { label: '交期', value: selectedSample.value?.delivery_date }
  ].flatMap(({ label, value }) => (value ? [{ label, value }] : []));
});
const sourceSummary = computed(() => {
  if (sourceError.value) return sourceError.value;
  return selectedSample.value ? `打样单共 ${selectedSample.value.demand_count ?? 0} 项要买` : '请先选择打样单';
});
</script>

<template>
  <section :ref="setFormPage" class="order-form h-full flex-col gap-12px" :aria-label="title">
    <div v-if="!canAdd" class="h-full flex-col-center gap-12px">
      <strong class="text-15px font-600">无权新建打样采购</strong>
      <p class="text-secondary">请联系管理员开通“采购单新增”权限后重试。</p>
      <ElButton @click="back">返回打样采购</ElButton>
    </div>

    <template v-else>
      <DetailHeader :title="title" :facts="facts">
        <template #actions>
          <FormSteps :current="isDetailStep ? 1 : 0" />
          <ElButton class="ml-12px" :disabled="saving" @click="back">
            {{ isDetailStep ? '返回选择' : '返回列表' }}
          </ElButton>
        </template>
      </DetailHeader>

      <ElAlert v-if="loadError" class="flex-none" type="error" :title="loadError" :closable="false" show-icon>
        <ElButton link type="primary" @click="initializePage">重新加载</ElButton>
      </ElAlert>

      <template v-if="!isDetailStep">
        <div class="min-h-0 flex-1 overflow-auto"><SourcePanel /></div>
        <FormActions
          submit-text="下一步：填写明细"
          :disabled="!canContinue || sourceLoading"
          @cancel="back"
          @submit="goToDetails"
        >
          <span class="mr-auto text-secondary" :class="{ 'is-blocked': sourceError }" role="status">
            {{ sourceSummary }}
          </span>
        </FormActions>
      </template>

      <!-- 全屏时提示、合计和提交按钮一起放大，不会被表格盖住 -->
      <div v-else class="detail-step" :class="{ 'is-fullscreen': detailFullscreen }">
        <section class="line-panel" aria-label="要买的料">
          <LineToolbar />
          <LineTable />
        </section>
        <FormActions
          submit-text="确认采购"
          :submitting="saving"
          :disabled="saving"
          @cancel="back"
          @submit="confirmPurchase"
        >
          <SummaryBar />
        </FormActions>
      </div>
    </template>

    <FinalReviewDialog v-if="finalReview" />
  </section>
</template>

<style scoped lang="scss">
.is-blocked {
  color: var(--erp-color-warning);
}

.detail-step {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 12px;

  &.is-fullscreen {
    position: fixed;
    z-index: 1900;
    inset: 0;
    padding: 12px;
    background: var(--erp-color-page);
  }
}

.line-panel {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
