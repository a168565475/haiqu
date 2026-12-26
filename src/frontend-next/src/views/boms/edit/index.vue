<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import DetailHeader from '@/components/page/detail-header.vue';
import PageState from '@/components/page/page-state.vue';
import BomLineImageManager from '../BomLineImageManager.vue';
import BomPendingCatalogDialog from '../BomPendingCatalogDialog.vue';
import BomProductConfirmationDialogs from '../BomProductConfirmationDialogs.vue';
import BomProductInfoDialog from '../BomProductInfoDialog.vue';
import { number } from '../bomEditorHelpers';
import BomPrint from '../modules/bom-print.vue';
import TaskPipeDialog from '../modules/task-pipe-dialog.vue';
import EditorTabs from './modules/editor-tabs.vue';
import LineDialog from './modules/line-dialog.vue';
import MaterialPanel from './modules/material-panel.vue';
import ChangeReasonDialog from './modules/change-reason-dialog.vue';
import ProblemDialog from './modules/problem-dialog.vue';
import ProductPanel from './modules/product-panel.vue';
import QuantityBar from './modules/quantity-bar.vue';
import { provideBomEditor, useBomEditor } from './use-bom-editor';

const router = useRouter();
const editor = useBomEditor();
provideBomEditor(editor);
const { bom, sections, loading, errorMessage, saving, verifying, canEdit, canVerify, structureMessage } = editor;
const { activeEditorTab, editorReferenceOptions, purchaseProblems } = editor;
const { productConfirmVisible, productConfirmItem, productConfirmLoading, productConfirmError, productInfoVisible } =
  editor;
const { pendingCatalogOpen, pendingCatalogBusy, pendingCatalogLines, pendingCatalogIds, canReviewCatalog } = editor;
const { imageManagerVisible, imageManagerZIndex, imagesBusy, uploadingCuttingImagesLineId, deletingCuttingImageId } =
  editor;
const { editingLineDraft, editingLineIndex, editingSection } = editor;

const status = computed(() =>
  bom.value?.status === 'VERIFIED'
    ? ({ label: '已确认', tone: 'active' } as const)
    : ({ label: '待确认', tone: 'waiting' } as const)
);
const facts = computed(() => {
  const current = bom.value;
  if (!current) return [];
  return [
    { label: '生产任务单', value: current.production_task_number || '—' },
    { label: '产品', value: current.product_name_snapshot || '—' },
    { label: '颜色', value: current.product_color_snapshot || '—' },
    { label: '规格', value: current.specification_snapshot || '—' },
    { label: '订单数量', value: `${number(current.order_quantity)} ${current.product_unit_name || ''}`.trim() }
  ];
});

const pipePreviewOpen = ref(false);
const pipeReadonlyReason = ref('');
const pipeAllowanceSaved = ref(false);

function openPipePreview() {
  pipeReadonlyReason.value = editor.hasUnsavedLines() ? '本页有没保存的修改，请先点“保存草稿”，再填整单余量。' : '';
  pipePreviewOpen.value = true;
}

/** 余量写进了 BOM，关闭弹窗后重新读取本单，否则再保存会提示版本已变 */
function closePipePreview() {
  pipePreviewOpen.value = false;
  if (pipeAllowanceSaved.value) editor.loadBom();
  pipeAllowanceSaved.value = false;
}

function printPage() {
  window.print();
}
</script>

<template>
  <PageState :loading="loading" :error="errorMessage" error-title="BOM 加载失败" @retry="editor.loadBom">
    <section
      v-if="bom && !loading"
      v-loading="saving || verifying"
      class="h-full min-h-0 flex-col gap-12px"
      aria-label="BOM 编辑"
    >
      <BomPrint :bom="bom" :sections="sections" />
      <DetailHeader class="shrink-0" :title="`编辑 BOM ${bom.bom_number || ''}`" :status="status" :facts="facts">
        <template #actions>
          <ElButton @click="printPage">预览打印</ElButton>
          <ElButton :disabled="saving || verifying" @click="openPipePreview">整单管材预览</ElButton>
          <ElButton v-if="canReviewCatalog" :disabled="pendingCatalogBusy" @click="pendingCatalogOpen = true">
            待核选档（{{ pendingCatalogIds.size }}）
          </ElButton>
          <ElButton v-if="canEdit" :loading="saving" :disabled="verifying" @click="editor.persistDraft()">
            保存草稿
          </ElButton>
          <ElButton
            v-if="canVerify"
            type="primary"
            :loading="verifying"
            :disabled="saving"
            @click="editor.submitVerification"
          >
            确认 BOM
          </ElButton>
        </template>
      </DetailHeader>

      <ElAlert
        v-if="structureMessage"
        class="shrink-0"
        data-testid="component-structure-notice"
        :title="structureMessage"
        type="warning"
        :closable="false"
        show-icon
      />
      <ElAlert
        v-if="purchaseProblems.length"
        class="shrink-0"
        data-testid="purchase-problem-notice"
        :title="`这张 BOM 有 ${purchaseProblems.length} 行采购用不了，补全后重新确认。`"
        type="warning"
        :closable="false"
        show-icon
      >
        <template #title>
          这张 BOM 有 {{ purchaseProblems.length }} 行采购用不了，补全后重新确认。
          <ElButton link type="primary" @click="editor.showServerProblems(purchaseProblems)">看是哪几行</ElButton>
        </template>
      </ElAlert>
      <QuantityBar />

      <div class="editor-body">
        <EditorTabs />
        <div
          v-show="activeEditorTab === 'product'"
          id="bom-product-panel"
          class="min-h-0 flex-1 overflow-auto"
          role="tabpanel"
          aria-labelledby="bom-product-tab"
        >
          <ProductPanel v-if="activeEditorTab === 'product'" />
        </div>
        <div
          v-show="activeEditorTab === 'materials'"
          id="bom-material-panel"
          class="min-h-0 flex-1"
          role="tabpanel"
          aria-label="BOM 用料"
        >
          <MaterialPanel />
        </div>
      </div>

      <BomProductConfirmationDialogs
        v-model="productConfirmVisible"
        :bom="bom"
        :product-confirm-item="productConfirmItem"
        :product-confirm-loading="productConfirmLoading"
        :product-confirm-error="productConfirmError"
        :colors="editorReferenceOptions?.product_colors || []"
        :format-number="number"
        @cancel="router.replace({ name: 'boms' })"
        @confirm="editor.confirmProductInformation"
      />
      <BomProductInfoDialog v-model="productInfoVisible" :bom="bom" />
      <BomPendingCatalogDialog
        v-if="pendingCatalogOpen && canReviewCatalog"
        :bom="bom"
        :lines="pendingCatalogLines"
        :busy="pendingCatalogBusy"
        @choose="editor.choosePendingCatalog"
        @undo="editor.undoPendingCatalog"
        @close="pendingCatalogOpen = false"
        @save="editor.persistDraft()"
      />
      <TaskPipeDialog
        v-if="pipePreviewOpen"
        :bom-id="bom.id"
        :readonly-reason="pipeReadonlyReason"
        @saved="pipeAllowanceSaved = true"
        @close="closePipePreview"
      />
      <LineDialog />
      <ProblemDialog />
      <ChangeReasonDialog />
      <BomLineImageManager
        v-model="imageManagerVisible"
        :line="editingLineDraft"
        :section-title="editingSection?.title || ''"
        :line-index="editingLineIndex"
        :can-edit="canEdit"
        :busy="imagesBusy"
        :uploading="Boolean(uploadingCuttingImagesLineId)"
        :deleting-image-id="deletingCuttingImageId"
        :z-index="imageManagerZIndex"
        :before-close="editor.beforeImageManagerClose"
        @upload="editor.uploadLineImages"
        @remove="editor.removeLineImage"
        @close="editor.closeImageManager"
        @closed="editor.resetImageManager"
      />
    </section>
    <template #actions>
      <ElButton @click="router.push({ name: 'boms' })">返回列表</ElButton>
    </template>
  </PageState>
</template>

<style scoped lang="scss">
.editor-body {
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
