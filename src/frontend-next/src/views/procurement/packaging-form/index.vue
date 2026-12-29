<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { ArrowDown } from '@element-plus/icons-vue';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PackagingPrintFiles from '../PackagingPrintFiles.vue';
import PackagingRequirementDialog from '../PackagingRequirementDialog.vue';
import BatchSettings from './modules/batch-settings.vue';
import BatchSummary from './modules/batch-summary.vue';
import KindSettings from './modules/kind-settings.vue';
import KindTable from './modules/kind-table.vue';
import MaterialTable from './modules/material-table.vue';
import PageAlerts from './modules/page-alerts.vue';
import ReviewDialog from './modules/review-dialog.vue';
import { usePackagingForm } from './use-packaging-form';

const route = useRoute();
const startsBlank = route.name === 'packaging-purchase-create' && !Object.keys(route.query).length;

const {
  canPurchase,
  groups,
  unavailableProducts,
  sessionId,
  etag,
  batchType,
  busy,
  pendingTaskIds,
  error,
  taskOptions,
  selectedTasks,
  groupIds,
  confirmed,
  canEdit,
  lockedTasks,
  loadPage,
  changeTasks,
  blockedGroups,
  requirementGroups,
  tableRows,
  editableRows,
  canEditRow,
  emptyTableText,
  supplierChoices,
  commonSupplier,
  commonDelivery,
  bulkSupplier,
  bulkDelivery,
  taskQuantity,
  setTaskQuantity,
  quantityError,
  wholeShares,
  priceError,
  selectedPrintFiles,
  changePrintFiles,
  savedPrintFiles,
  readyRows,
  pricedMaterials,
  completeLineCount,
  supplierCount,
  savedDrafts,
  totalAmount,
  draftSuppliers,
  review,
  requirement,
  openRequirement,
  kinds,
  addKind,
  canAddKind,
  applyRequirement,
  openReview,
  closeReview,
  showSupplierSheets,
  submitReview,
  back
} = usePackagingForm();

const { rows: kindRows, missingCount, error: kindError, saving: kindSaving } = kinds;
const kindSettings = ref<InstanceType<typeof KindSettings>>();

const missingProducts = computed(() =>
  unavailableProducts.value.filter(product => selectedTasks.value.includes(product.production_task_id))
);
const taskNumber = (taskId: string) => taskOptions.value.find(task => task.id === taskId)?.number || '';

const summary = computed(() => ({
  quantityError: quantityError.value || priceError.value,
  pricedCount: pricedMaterials.value.length,
  completeCount: completeLineCount.value,
  supplierCount: supplierCount.value,
  draftCount: savedDrafts.value.length,
  total: totalAmount.value
}));
const canSubmit = computed(() => canEdit.value && !quantityError.value && !priceError.value);
const canSaveDraft = computed(() => canSubmit.value && draftSuppliers.value.length > 0);
const canConfirm = computed(() => canSubmit.value && savedDrafts.value.length + readyRows.value.length > 0);
</script>

<template>
  <section v-if="canPurchase" class="h-full flex-col" aria-label="填写包材采购">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <DetailHeader title="填写包材采购">
        <template #actions>
          <ElButton :disabled="busy" @click="back">返回列表</ElButton>
          <ElButton :disabled="busy" @click="loadPage(true)">刷新</ElButton>
        </template>
      </DetailHeader>
      <PageAlerts
        :error="error"
        :unavailable-products="missingProducts"
        :blocked-groups="blockedGroups"
        :task-number="taskNumber"
      />
      <PagePanel title="本批设置">
        <BatchSettings
          v-model:batch-type="batchType"
          :guided="startsBlank"
          :tasks="taskOptions"
          :selected-tasks="pendingTaskIds ?? selectedTasks"
          :locked-tasks="lockedTasks"
          :loading="busy"
          :tasks-disabled="busy || confirmed"
          :suppliers="supplierChoices"
          :supplier-id="commonSupplier"
          :delivery-date="commonDelivery"
          :editable="canEdit"
          :has-rows="editableRows.length > 0"
          @tasks="changeTasks"
          @supplier="bulkSupplier"
          @delivery="bulkDelivery"
        />
      </PagePanel>
      <PagePanel title="采购明细" :note="`${tableRows.length} 项`" flush>
        <template #actions>
          <ElButton :disabled="!canEdit || !requirementGroups.length" @click="openRequirement('add')">
            新增包材
          </ElButton>
        </template>
        <MaterialTable
          :rows="tableRows"
          :suppliers="supplierChoices"
          :empty-text="emptyTableText"
          :can-edit-row="canEditRow"
          :task-quantity="taskQuantity"
          :whole-shares="wholeShares"
          :selected-print-files="selectedPrintFiles"
          @quantity="setTaskQuantity"
          @print-files="changePrintFiles"
          @requirement="openRequirement"
        />
      </PagePanel>
      <PagePanel
        v-if="kindRows.length || kindError"
        title="BOM 里没录的包材"
        :note="missingCount ? `${missingCount} 项` : ''"
        flush
      >
        <template #actions>
          <ElButton :disabled="busy || !kinds.kinds.value.length" @click="kindSettings?.open(kinds.kinds.value)">
            设置常用包材
          </ElButton>
        </template>
        <KindTable
          :rows="kindRows"
          :error="kindError"
          :editable="canEdit && !kindSaving"
          :can-add="canAddKind"
          @add="addKind"
          @skip="kinds.skip"
          @retry="kinds.load"
        />
      </PagePanel>
      <PagePanel v-if="savedPrintFiles.length" title="本批已上传的唛头 / 印刷附件">
        <ul class="flex-col gap-8px">
          <li v-for="item in savedPrintFiles" :key="item.id">
            <span class="mr-8px">{{ item.label }}</span>
            <PackagingPrintFiles :files="item.files" />
          </li>
        </ul>
      </PagePanel>
    </div>

    <!-- 已确认的批次只剩查看，不放“取消”，免得被当成取消采购 -->
    <footer
      v-if="confirmed"
      class="flex items-center gap-8px border-t-1 border-line border-solid bg-surface px-16px py-8px"
    >
      <BatchSummary v-bind="summary" />
      <ElButton type="primary" @click="showSupplierSheets">查看本批供应商采购表</ElButton>
    </footer>
    <FormActions
      v-else
      submit-text="统一确认采购"
      :submitting="busy"
      :disabled="!canConfirm"
      @cancel="back"
      @submit="openReview('confirm')"
    >
      <BatchSummary v-bind="summary" />
      <ElDropdown trigger="click" placement="top-end" :disabled="!canSaveDraft" @command="openReview('save', $event)">
        <ElButton :disabled="!canSaveDraft">
          按供应商保存草稿
          <ElIcon class="ml-4px"><ArrowDown /></ElIcon>
        </ElButton>
        <template #dropdown>
          <ElDropdownMenu>
            <ElDropdownItem v-for="supplier in draftSuppliers" :key="supplier.id" :command="supplier.id">
              {{ supplier.supplier_name }}
            </ElDropdownItem>
          </ElDropdownMenu>
        </template>
      </ElDropdown>
    </FormActions>

    <PackagingRequirementDialog
      v-if="requirement"
      v-bind="requirement"
      :groups="requirementGroups"
      :source-groups="groups"
      :page-group-ids="groupIds"
      :session-id="sessionId"
      :etag="etag"
      @close="requirement = null"
      @saved="applyRequirement"
    />
    <KindSettings ref="kindSettings" @saved="kinds.load" />
    <ReviewDialog
      v-if="review"
      v-model="review"
      :busy="busy"
      :suppliers="supplierChoices"
      :saved-drafts="savedDrafts"
      @close="closeReview"
      @submit="submitReview"
    />
  </section>
  <ElEmpty v-else description="当前账号没有办理包材采购权限" />
</template>
