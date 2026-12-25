<script setup lang="ts">
import { computed } from 'vue';
import DraftNotice from '@/components/assistant/draft-notice.vue';
import SupplierCreateDrawer from '@/components/procurement/SupplierCreateDrawer.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import PurchaseSetPricingDialog from '../PurchaseSetPricingDialog.vue';
import { provideOrderForm } from './form-context';
import BatchAlerts from './modules/batch-alerts.vue';
import FinalReviewDialog from './modules/final-review-dialog.vue';
import FormSteps from './modules/form-steps.vue';
import LineTable from './modules/line-table.vue';
import LineToolbar from './modules/line-toolbar.vue';
import ProductPanel from './modules/product-panel.vue';
import SourcePanel from './modules/source-panel.vue';
import SummaryBar from './modules/summary-bar.vue';
import SupplierReviewDialog from './modules/supplier-review-dialog.vue';
import { useOrderForm } from './use-order-form';
import { productColorText } from './use-product-selection';

/** 三个入口共用：选采购来源、按来源填明细（打样单）、在采购需求里新增批次 */
const page = useOrderForm();
provideOrderForm(page);
const {
  setFormPage,
  canAdd,
  isBatchMode,
  isDetailStep,
  isSampleSource,
  saving,
  loadError,
  sourceError,
  sourceLoading,
  preselectionError,
  optionsLoading,
  options,
  group,
  displayedBatchNumber,
  selectedTask,
  selectedProduct,
  selectedBomIds,
  productRows,
  unstartedGroups,
  selectedTaskId,
  canContinueToDetails,
  canCreateSupplier,
  supplierCreateVisible,
  addCreatedSupplier,
  sectionPickerOpen,
  awaitingSection,
  pendingSupplierBatch,
  supplierBatchReview,
  finalBatchReview,
  editingSetId,
  setSource,
  setCandidates,
  defaultSetQuantity,
  saveSet,
  detailFullscreen,
  initializePage,
  goToDetails,
  confirmPurchase,
  assistantDraft,
  back
} = page;

const title = computed(() => {
  if (isBatchMode.value) return '新增采购批次';
  return isDetailStep.value ? '填写采购明细' : '新建采购需求';
});
const backText = computed(() => {
  if (isBatchMode.value) return '返回采购需求';
  return isDetailStep.value ? '返回选择' : '返回列表';
});

const facts = computed(() => {
  if (!isDetailStep.value) return [];
  const rows: Array<[string, string | null | undefined]> = isBatchMode.value
    ? [
        ['生产任务单', group.value?.production_task_number_snapshot],
        ['批次', displayedBatchNumber.value ? `第 ${displayedBatchNumber.value} 批` : ''],
        ['客户', group.value?.customer_name_snapshot],
        ['订单交期', group.value?.order_delivery_date]
      ]
    : [
        [isSampleSource.value ? '打样单' : '生产订单', selectedTask.value?.source_number],
        ['客户', selectedTask.value?.customer_name],
        ['交期', selectedTask.value?.delivery_date]
      ];
  const product = isSampleSource.value ? null : selectedProduct.value;
  if (product) {
    rows.push(
      ['产品', product.product_name],
      ['规格', product.specification || '—'],
      ['颜色', productColorText(product)]
    );
  }
  return rows.flatMap(([label, value]) => (value ? [{ label, value }] : []));
});

const onlyExistingGroups = computed(() => !productRows.value.length && unstartedGroups.value.length > 0);
const sourceSummary = computed(() => {
  if (onlyExistingGroups.value) return '本单产品都已建需求，请从上面的需求进入填写';
  if (sourceError.value) return sourceError.value;
  if (!selectedTaskId.value) return '请先选择采购来源';
  if (isSampleSource.value) return `打样单共 ${selectedTask.value?.demand_count ?? 0} 项采购需求`;
  return selectedBomIds.value.length ? `已选 ${selectedBomIds.value.length} 个产品` : '请勾选本次采购的产品';
});
</script>

<template>
  <section :ref="setFormPage" class="order-form h-full flex-col gap-12px" :aria-label="title">
    <div v-if="!canAdd" class="h-full flex-col-center gap-12px">
      <strong class="text-15px font-600">无权新建采购需求</strong>
      <p class="text-secondary">请联系管理员开通“采购订单新增”权限后重试。</p>
      <ElButton @click="back">返回采购需求列表</ElButton>
    </div>

    <template v-else>
      <DetailHeader :title="title" :facts="facts">
        <template #actions>
          <FormSteps :current="isDetailStep ? 1 : 0" />
          <ElButton class="ml-12px" :disabled="saving" @click="back">{{ backText }}</ElButton>
        </template>
      </DetailHeader>

      <ElAlert v-if="loadError" class="flex-none" type="error" :title="loadError" :closable="false" show-icon>
        <ElButton link type="primary" @click="initializePage">重新加载</ElButton>
      </ElAlert>

      <DraftNotice :draft="assistantDraft" />

      <template v-if="!isDetailStep">
        <ElAlert
          v-if="preselectionError"
          class="flex-none"
          type="warning"
          :title="preselectionError"
          :closable="false"
          show-icon
          data-testid="purchase-tracking-source-error"
        >
          <ElButton link type="primary" :disabled="sourceLoading || optionsLoading" @click="initializePage">
            重新读取来源
          </ElButton>
        </ElAlert>
        <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto">
          <SourcePanel />
          <ProductPanel v-if="selectedTask" />
        </div>
        <FormActions
          submit-text="下一步：填写明细"
          :submitting="saving"
          :disabled="!canContinueToDetails || sourceLoading || saving"
          @cancel="back"
          @submit="goToDetails"
        >
          <span
            class="mr-auto text-secondary"
            :class="{ 'is-blocked': sourceError && !onlyExistingGroups }"
            role="status"
          >
            {{ sourceSummary }}
          </span>
        </FormActions>
      </template>

      <!-- 全屏时提示、合计和提交按钮一起放大，不会被表格盖住 -->
      <div v-else class="detail-step" :class="{ 'is-fullscreen': detailFullscreen }">
        <BatchAlerts />
        <section class="line-panel" :aria-label="isSampleSource ? '样品采购需求' : '采购明细'">
          <LineToolbar :inert="sectionPickerOpen" />
          <LineTable />
        </section>
        <FormActions
          submit-text="确认采购"
          :submitting="saving"
          :disabled="awaitingSection || saving || Boolean(pendingSupplierBatch)"
          :inert="sectionPickerOpen"
          @cancel="back"
          @submit="confirmPurchase"
        >
          <SummaryBar />
        </FormActions>
      </div>
    </template>

    <SupplierCreateDrawer
      v-if="canCreateSupplier && supplierCreateVisible"
      v-model:visible="supplierCreateVisible"
      @created="addCreatedSupplier"
    />
    <SupplierReviewDialog v-if="supplierBatchReview" />
    <FinalReviewDialog v-if="finalBatchReview" />
    <PurchaseSetPricingDialog
      v-if="setSource"
      :key="editingSetId"
      :source="setSource"
      :lines="setCandidates"
      :suppliers="options.suppliers"
      :default-quantity="defaultSetQuantity"
      @apply="saveSet"
      @close="editingSetId = ''"
    />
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
