<script setup lang="ts">
import { computed, useTemplateRef } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import StepBar from '@/components/page/step-bar.vue';
import InquiryProductDialog from '@/components/inquiries/InquiryProductDialog.vue';
import ProductionTaskImportPanel from '@/components/production/ProductionTaskImportPanel.vue';
import { deliveryMethodLabels, priorityLabels } from '../task-labels';
import { money } from './create-model';
import ManualLines from './modules/manual-lines.vue';
import PlanFields from './modules/plan-fields.vue';
import RequirementRows from './modules/requirement-rows.vue';
import ReviewDialog from './modules/review-dialog.vue';
import SourceLines from './modules/source-lines.vue';
import SourceOrders from './modules/source-orders.vue';
import { useTaskCreate } from './use-task-create';

const importPanel = useTemplateRef<InstanceType<typeof ProductionTaskImportPanel>>('importPanel');
const {
  manualMode,
  appliedImportId,
  importActive,
  canImport,
  loading,
  submitting,
  activeStep,
  reviewVisible,
  saveError,
  options,
  taskNumberSuffix,
  taskNumber,
  plan,
  pmcApproval,
  productSummaries,
  currentAmount,
  currentQuantity,
  setRequirement,
  nextStep,
  previousStep,
  manualPayload,
  save,
  clearImportForm,
  applyImport,
  importDisplayValue,
  employeeNames,
  salespersonName,
  salespersonOptions,
  openMode,
  backToList,
  hasSalesContext,
  sourceLoadError,
  orderLoading,
  sourceSearchKeyword,
  orderChoices,
  selectedOrderId,
  selectedBatchId,
  order,
  colorLines,
  activeBatches,
  selectedBatch,
  sourceLine,
  salesOrderLine,
  sourceName,
  sourceDescription,
  sourceAmount,
  unitName,
  remainingSummary,
  sourceAmountsReady,
  searchSourceOrders,
  selectSourceOrder,
  changeBatch,
  sourceProductText,
  sourceBatchText,
  categories,
  catalogUnits,
  catalogColors,
  catalogError,
  manualProducts,
  editorVisible,
  editorRevision,
  editingKey,
  editorItem,
  editManual,
  confirmManual,
  removeManual,
  manualUnitName,
  manualDescription,
  manualAmount
} = useTaskCreate(importPanel);

const steps = computed(() => [manualMode.value ? '录入产品' : '选择产品', '生产安排并提交']);
const currentStep = computed(() => (activeStep.value === 1 ? 0 : 1));
const sourceNote = computed(() =>
  order.value ? `${order.value.order_number}，批次 ${selectedBatch.value?.batch_number || '—'}` : ''
);
const submitHint = computed(() =>
  pmcApproval.value
    ? '保存草稿后可以继续修改，提交 PMC 后进入确认流程。'
    : '创建后进入待检验。整单产品的 BOM 都确认后，可在任务详情中计划排产。'
);

const reviewFacts = computed(() => [
  { label: '任务单号', value: taskNumber.value },
  { label: '来源', value: manualMode.value ? '手动创建' : sourceNote.value },
  { label: '业务员', value: salespersonName(plan.salespersonId) },
  { label: '生产跟单员', value: employeeNames(plan.followerIds, '') },
  { label: '下单日期', value: plan.orderDate },
  { label: '交期', value: plan.deliveryDate },
  { label: '计划开始', value: plan.plannedStartDate || '待确认' },
  { label: '计划完工', value: plan.plannedEndDate || '待确认' },
  { label: '优先级', value: priorityLabels[plan.productionPriority] },
  { label: '生产批号', value: plan.productionBatchNumber },
  { label: '交货方式', value: deliveryMethodLabels[plan.deliveryMethod] },
  { label: '订单误差', value: `${plan.tolerance}%` },
  { label: '税务', value: plan.includesTax ? `含税 ${plan.taxRate}%` : '不含税' },
  { label: '返单', value: plan.isRepeat ? '是' : '否' },
  ...(manualMode.value ? [{ label: '产前确认样', value: plan.preproductionSample ? '是' : '否' }] : [])
]);
</script>

<template>
  <section v-loading="loading" class="h-full flex-col" aria-label="新增生产任务单">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <header
        class="flex-y-center flex-wrap gap-x-20px gap-y-8px border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px"
      >
        <h1 class="text-20px font-600 leading-28px">新增生产任务单</h1>
        <div role="group" aria-label="创建方式">
          <ElButtonGroup>
            <ElButton
              :type="manualMode ? undefined : 'primary'"
              :aria-pressed="!manualMode"
              @click="openMode('production-task-create')"
            >
              从销售订单创建
            </ElButton>
            <ElButton
              :type="manualMode ? 'primary' : undefined"
              :aria-pressed="manualMode"
              @click="openMode('production-task-manual-create')"
            >
              手动创建
            </ElButton>
          </ElButtonGroup>
        </div>
        <StepBar class="ml-auto w-320px" label="新增生产任务单步骤" :steps="steps" :current="currentStep" />
      </header>

      <ProductionTaskImportPanel
        v-if="manualMode && (canImport || importActive)"
        ref="importPanel"
        :payload="manualPayload()"
        :applied-id="appliedImportId"
        :has-edits="manualProducts.length > 0 || Boolean(taskNumberSuffix)"
        :busy="submitting"
        :display-value="importDisplayValue"
        @apply="applyImport"
        @clear="clearImportForm"
      />

      <template v-if="activeStep === 1 && !manualMode">
        <ElAlert v-if="sourceLoadError" type="error" show-icon :closable="false" :title="sourceLoadError" />
        <PagePanel title="销售订单" :note="order ? '' : '点一行，选择要生产的订单'" flush>
          <SourceOrders
            v-model:keyword="sourceSearchKeyword"
            v-model:batch-id="selectedBatchId"
            :rows="orderChoices"
            :loading="orderLoading"
            :order="order"
            :batches="activeBatches"
            :batch="selectedBatch"
            :selected-id="selectedOrderId"
            :searchable="!hasSalesContext"
            :product-text="sourceProductText"
            :batch-text="sourceBatchText"
            @search="searchSourceOrders"
            @select="selectSourceOrder"
            @change-batch="changeBatch"
          />
        </PagePanel>
        <PagePanel v-if="order" title="本次生产产品" :note="`${sourceNote}，可分配 ${remainingSummary}`" flush>
          <ElAlert
            v-if="!sourceAmountsReady"
            type="error"
            show-icon
            :closable="false"
            title="来源销售订单尚未保存人民币金额，请先完善销售订单。"
          />
          <SourceLines
            :order-id="order.id"
            :lines="colorLines"
            :source-line="sourceLine"
            :order-line="salesOrderLine"
            :name="sourceName"
            :description="sourceDescription"
            :amount="sourceAmount"
            :unit-name="unitName"
          />
        </PagePanel>
      </template>

      <template v-if="activeStep === 1 && manualMode">
        <PagePanel :title="editingKey ? '修改产品' : '录入产品'">
          <InquiryProductDialog
            :key="editorRevision"
            v-model="editorVisible"
            embedded
            hide-summary
            group-identity-fields
            business-title="本次生产内容"
            scene="sales-order"
            :item="editorItem"
            :categories="categories"
            :units="catalogUnits"
            :colors="catalogColors"
            :currencies="[{ code: 'CNY' }]"
            quotation-currency="CNY"
            can-upload
            :close-on-confirm="false"
            :catalog-error="catalogError"
            :pending-image="manualProducts.find(row => row.key === editingKey)?.file"
            @confirm="confirmManual"
          />
        </PagePanel>
        <PagePanel title="已录入产品" :note="`${manualProducts.length} 项`" flush>
          <ManualLines
            :products="manualProducts"
            :editing-key="editingKey"
            :removable="!importActive"
            :unit-name="manualUnitName"
            :description="manualDescription"
            :amount="manualAmount"
            @edit="editManual"
            @remove="removeManual"
          />
        </PagePanel>
      </template>

      <template v-if="activeStep === 3">
        <PagePanel title="生产安排" :note="manualMode ? '' : '业务员和下单日期沿用销售订单'">
          <PlanFields
            v-model="plan"
            v-model:task-number-suffix="taskNumberSuffix"
            :options="options"
            :salespeople="salespersonOptions"
            :manual="manualMode"
          />
        </PagePanel>
        <PagePanel title="包装和生产要求" flush>
          <RequirementRows :rows="productSummaries" @change="setRequirement" />
        </PagePanel>
      </template>
    </div>

    <footer class="flex-y-center gap-8px border-t-1 border-line border-solid bg-surface px-16px py-8px">
      <p v-if="productSummaries.length" class="flex gap-24px">
        <span>
          <span class="mr-8px text-secondary">本次生产</span>
          {{ currentQuantity }}
        </span>
        <span>
          <span class="mr-8px text-secondary">本次金额</span>
          <strong class="font-600">¥ {{ money(currentAmount) }}</strong>
        </span>
      </p>
      <div class="ml-auto flex gap-8px">
        <ElButton v-if="activeStep === 1" @click="backToList">返回列表</ElButton>
        <ElButton v-else :disabled="submitting" @click="previousStep">上一步</ElButton>
        <ElButton type="primary" :disabled="loading || orderLoading" @click="nextStep">
          {{ activeStep === 1 ? '下一步' : '核对并提交' }}
        </ElButton>
      </div>
    </footer>

    <ReviewDialog
      v-if="reviewVisible"
      v-model="reviewVisible"
      :facts="reviewFacts"
      :rows="productSummaries"
      :hint="submitHint"
      :quantity="currentQuantity"
      :amount="money(currentAmount)"
      :submitting="submitting"
      :error="saveError"
      :pmc-approval="pmcApproval"
      :draft-only="importActive"
      @save="save"
    />
  </section>
</template>
