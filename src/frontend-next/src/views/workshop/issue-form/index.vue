<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Guide } from '@element-plus/icons-vue';
import { materialIssueProductImageUrl } from '@/api/materialIssues';
import DraftNotice from '@/components/assistant/draft-notice.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import MaterialIssuePartitions from '@/components/workshop/MaterialIssuePartitions.vue';
import SewingColorQuantities from '@/components/workshop/SewingColorQuantities.vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import MaterialIssueConfirmation from '../material-issues/MaterialIssueConfirmation.vue';
import MaterialIssueOverageDialog from '../material-issues/MaterialIssueOverageDialog.vue';
import { issueFormTitle, planCategoryLabels } from './issue-scope';
import BlockerNotice from './modules/blocker-notice.vue';
import IssueActions from './modules/issue-actions.vue';
import IssueFields from './modules/issue-fields.vue';
import ProductStrip from './modules/product-strip.vue';
import ReferenceSetField from './modules/reference-set-field.vue';
import { useIssueForm } from './use-issue-form';

/** 点了引导才加载 */
const IssueGuide = defineAsyncComponent(() => import('./issue-guide.vue'));

const router = useRouter();
const partitions = ref<InstanceType<typeof MaterialIssuePartitions> | null>(null);
const issueForm = useIssueForm(partitions);
const {
  warehouseDirect,
  editing,
  taskScope,
  taskScoped,
  taskPackaging,
  taskMetal,
  taskSewing,
  taskAssembly,
  taskRaw,
  requirements,
  blockers,
  selected,
  allocations,
  form,
  planCategory,
  planContextActive,
  useReferenceSets,
  workshopName,
  taskNumber,
  customerName,
  pipeInRoots,
  showSemiPartition,
  showPipeDeduction,
  recipients,
  recordedRows,
  directRows,
  productUnits,
  orderCounts,
  shownProducts,
  canSavePackaging,
  canSubmitPackaging,
  referenceSetInput,
  referenceSets,
  sewingCounts,
  assembly,
  referenceColorId,
  commonOrderUnit,
  orderUnit,
  changeReferenceSets,
  confirmColors,
  loading,
  loadError,
  contextError,
  initialize,
  saving,
  directPreview,
  directError,
  directResultId,
  directSummary,
  overageReview,
  finishOverageReview,
  save,
  confirmDirectIssue,
  openDirectResult,
  assistantDraft,
  assistantQuantities
} = issueForm;

const canGuide = computed(() => !warehouseDirect && !editing.value);
const { guiding, closeGuide } = useGuideSwitch(() => !warehouseDirect);

const headline = computed(() => [
  { label: '生产任务单号', value: [taskNumber.value, customerName.value].filter(Boolean).join(' · ') || '—' },
  { label: '领料车间', value: workshopName.value || '—' },
  ...(planContextActive.value ? [{ label: '来源', value: planCategoryLabels[planCategory.value] }] : [])
]);
const rawLabel = computed(() => (taskSewing.value ? '辅料' : '原材料'));
const semiLabel = computed(() => (taskSewing.value ? '裁片' : '半成品'));
const productImage = computed(() => {
  const imageId = shownProducts.value[0]?.image_file_id;
  return imageId && form.production_task_id ? materialIssueProductImageUrl(form.production_task_id, imageId) : '';
});
/** 整单领料不分产品；单款领料要先有产品才能列物料 */
const ready = computed(() =>
  Boolean(taskScoped.value ? form.production_task_id && form.workshop_id : form.product_line_id)
);

function backToSource() {
  if (warehouseDirect) router.push({ name: 'material-issues' });
  else router.push({ name: taskAssembly.value ? 'workshop-assembly-plan' : 'workshop-metalworking-plan' });
}

onMounted(initialize);
</script>

<template>
  <section class="issue-page h-full min-h-0" data-testid="material-issue-form">
    <div v-if="directResultId" class="h-full flex-col-center gap-12px">
      <strong class="text-15px font-600">已确认出库</strong>
      <ElButton type="primary" @click="openDirectResult">查看领料单</ElButton>
    </div>
    <PageState v-else :loading="loading" :error="loadError" error-title="领料单数据未完整加载" @retry="initialize">
      <div v-if="contextError" class="h-full flex-col-center gap-12px p-24px">
        <strong class="text-15px font-600">暂时不能领料</strong>
        <p class="text-secondary">
          {{ warehouseDirect ? '请从车间领料重新选择可办理的生产任务和作业。' : contextError }}
        </p>
        <ElButton type="primary" @click="backToSource">
          {{ warehouseDirect ? '返回车间领料' : '返回作业计划' }}
        </ElButton>
      </div>
      <div v-else class="h-full flex-col">
        <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px" :inert="saving || directPreview">
          <DetailHeader :title="issueFormTitle(taskScope, editing)" :facts="headline">
            <template v-if="canGuide && !guiding" #actions>
              <ElButton :icon="Guide" @click="guiding = true">教我填</ElButton>
            </template>
          </DetailHeader>

          <DraftNotice :draft="assistantDraft" />

          <PagePanel title="领料信息">
            <div class="flex flex-wrap items-center gap-x-40px gap-y-12px">
              <ProductStrip v-if="shownProducts.length" :products="shownProducts" :image-url="productImage" />
              <IssueFields v-model="form" :recipients="recipients" />
            </div>
          </PagePanel>

          <BlockerNotice
            v-if="blockers.length"
            :blockers="blockers"
            :partition-names="showSemiPartition ? `${rawLabel}与${semiLabel}` : undefined"
          />

          <MaterialIssuePartitions
            v-if="ready"
            ref="partitions"
            class="issue-tables shrink-0"
            :task-packaging="taskPackaging"
            :task-metal="taskMetal"
            :task-sewing="taskSewing"
            :task-assembly="taskAssembly"
            :semi-set-count="assembly.countFor"
            :task-materials="taskRaw && !taskMetal"
            :requirements="requirements"
            :selected="selected"
            :assistant-quantities="assistantQuantities"
            :allocations="allocations"
            :pipe-in-roots="pipeInRoots"
            :use-reference-sets="useReferenceSets"
            :reference-sets="referenceSets"
            :reference-color-id="referenceColorId"
            :sewing-counts="sewingCounts"
            :product-units="productUnits"
            :order-counts="orderCounts"
            :show-semi-partition="showSemiPartition"
            :show-pipe-deduction-columns="showPipeDeduction"
            @confirm-colors="confirmColors"
          >
            <template v-if="useReferenceSets && (!taskAssembly || assembly.raw.length)" #order-quantity="{ color }">
              <ReferenceSetField
                input-id="issue-reference-sets"
                :label="`${color ? `${color} · ` : ''}按订单`"
                field-name="按订单"
                :unit="orderUnit"
                :model-value="referenceSetInput"
                @update:model-value="changeReferenceSets"
              />
            </template>
            <template v-if="taskAssembly" #section-quantity="{ section }">
              <ReferenceSetField
                v-if="section === 'PIPE'"
                input-id="issue-pipe-sets"
                label="按订单"
                field-name="管材按订单"
                :unit="commonOrderUnit"
                :model-value="assembly.pipe"
                @update:model-value="assembly.change('PIPE', $event)"
              />
              <SewingColorQuantities
                v-else-if="section === 'SEWN_PART' && assembly.colors.size"
                group="车缝"
                :colors="assembly.colors"
                :units="productUnits"
                :order-counts="orderCounts"
                :model-value="assembly.sewingCounts"
                @update:model-value="assembly.changeSewing"
              />
            </template>
          </MaterialIssuePartitions>
          <p v-else-if="!loading" class="py-40px text-center text-secondary">
            {{ taskScoped ? '请选择生产任务单和领料车间。' : '请先从作业计划带入生产订单与产品。' }}
          </p>
        </div>

        <IssueActions
          :rows="recordedRows"
          :raw-label="rawLabel"
          :semi-label="showSemiPartition ? semiLabel : undefined"
          :editing="editing"
          :direct="warehouseDirect"
          :saving="saving"
          :can-save="!taskPackaging || canSavePackaging"
          :can-submit="!taskPackaging || canSubmitPackaging"
          @back="router.back()"
          @save="save"
        />

        <MaterialIssueOverageDialog
          v-if="overageReview"
          :rows="overageReview.rows"
          :task-number="taskNumber"
          :task-issue="taskRaw"
          :task-materials="taskRaw && !taskMetal"
          :direct="warehouseDirect"
          @decide="finishOverageReview"
        />
        <MaterialIssueConfirmation
          v-if="warehouseDirect && directPreview"
          v-model="directPreview"
          direct
          :rows="directRows"
          :pipe-in-roots="pipeInRoots"
          :task-issue="taskScoped"
          :summary="directSummary"
          :acting="saving"
          :preview-error="directError"
          preview-ready
          @refresh="save(true)"
          @confirm="confirmDirectIssue"
        />
      </div>
      <template #actions><ElButton @click="router.back()">返回</ElButton></template>
    </PageState>
    <IssueGuide v-if="guiding" :issue="issueForm" :materials="partitions" @close="closeGuide" />
  </section>
</template>

<style scoped lang="scss">
/* 领料明细表是共用组件，外框、标题和输入框宽度按本页的内容块对齐 */
.issue-tables {
  gap: 12px;

  :deep(.partition) {
    border-radius: var(--erp-radius-surface);
    background: var(--erp-color-surface);
  }

  :deep(.partition > header) {
    min-height: 44px;
    flex-wrap: wrap;
    gap: 4px 12px;
    padding: 6px 16px;
  }

  :deep(.partition > header h2) {
    font-size: 15px;
    font-weight: 600;
    line-height: 24px;
  }

  :deep(.selected-heading) {
    min-height: 44px;
    padding: 6px 16px;
  }

  :deep(.selected-heading h3) {
    font-size: 14px;
    font-weight: 600;
  }

  :deep(.partition .el-table th.el-table__cell) {
    height: 36px;
  }

  :deep(.partition .el-table .cell) {
    padding: 0 8px;
  }

  // 数量框靠近“约 112px”，留出单位后仍放得下“缺单套用量，手填”
  :deep(.quantity-input) {
    width: 120px;
  }

  :deep(.quantity-input .el-input__wrapper) {
    padding: 1px 8px;
  }

  :deep(.quantity-input .el-input__inner::placeholder) {
    font-size: 11px;
  }
}
</style>

<style lang="scss">
@use './issue-dialog';
</style>
