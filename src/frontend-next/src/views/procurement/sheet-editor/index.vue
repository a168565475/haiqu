<script setup lang="ts">
import { computed } from 'vue';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import PurchaseSheetOriginalPreview from '@/components/procurement/PurchaseSheetOriginalPreview.vue';
import PurchaseSheetPublishConfirm from '@/components/procurement/PurchaseSheetPublishConfirm.vue';
import ImageField from './modules/image-field.vue';
import PrintFiles from './modules/print-files.vue';
import SheetFacts from './modules/sheet-facts.vue';
import { money } from './sheet-text';
import { useSheetEditor } from './use-sheet-editor';

const {
  sheet,
  loading,
  loadError,
  busy,
  packaging,
  canNewVersion,
  canPublish,
  isPublished,
  editable,
  autoSeal,
  publishing,
  publishVisible,
  publishError,
  publishBlocked,
  originalPreview,
  previewLoading,
  previewError,
  refreshOriginalPreview,
  load,
  runAction,
  publish,
  confirmPublish,
  downloadXlsx,
  newVersion,
  back,
  cellChanges,
  restoredCells,
  selectedCell,
  selectedSavedCell,
  displayError,
  displayConflict,
  pendingDisplayChanges,
  toggleCellRestore,
  changeCell,
  saveDisplay,
  cancelDisplay,
  representativeImageLine,
  hasRepresentativeImage,
  sealImage,
  lineImage,
  uploadLineImage,
  removeLineImage,
  uploadSealImage,
  removeSealImage
} = useSheetEditor();

/** 有没保存的填写时，其他操作都先停用，避免丢内容 */
const locked = computed(() => busy.value || pendingDisplayChanges.value);
const status = computed(() =>
  isPublished.value ? { label: '已发布', tone: 'done' as const } : { label: '草稿', tone: 'neutral' as const }
);
const amount = computed(() => money(sheet.value?.total_amount ?? null));

const facts = computed(() => {
  if (!sheet.value) return [];
  const { order, lines, purchase_date: date } = sheet.value.content_snapshot;
  const source =
    order.source_type === 'SAMPLE'
      ? { label: '打样单号', value: order.source_number || '—' }
      : { label: '生产任务单号', value: order.production_task_number || sheet.value.production_task_number || '—' };
  return [
    source,
    { label: '采购日期', value: date || '—' },
    { label: '采购记录金额', value: `${amount.value}（共 ${lines.length} 项明细）` }
  ];
});

const editHint = computed(() => {
  if (!editable.value) return '';
  return pendingDisplayChanges.value ? '有未保存的填写' : '点击格子可直接填写';
});
const restoreText = computed(() => (restoredCells.value.has(selectedCell.value) ? '撤销还原' : '恢复此格原值'));
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="采购表加载失败" @retry="load">
    <section v-if="sheet" class="h-full" :aria-busy="busy" aria-label="供应商采购表">
      <div class="h-full flex-col gap-12px" :inert="publishVisible || undefined">
        <DetailHeader
          :title="`供应商采购表 ${sheet.sheet_number} V${sheet.version_number}`"
          :status="status"
          :facts="facts"
        >
          <template #actions>
            <ElButton :disabled="locked" @click="back">返回列表</ElButton>
            <ElButton :disabled="locked" @click="runAction(downloadXlsx)">导出 Excel</ElButton>
            <template v-if="editable">
              <ElButton
                data-testid="sheet-display-cancel"
                :disabled="busy || !pendingDisplayChanges"
                @click="runAction(cancelDisplay)"
              >
                取消
              </ElButton>
              <ElButton
                type="primary"
                plain
                data-testid="sheet-display-save"
                :disabled="busy || !pendingDisplayChanges || displayConflict"
                @click="runAction(saveDisplay)"
              >
                保存
              </ElButton>
            </template>
            <ElButton
              v-if="isPublished"
              type="primary"
              :disabled="busy || !canNewVersion"
              @click="runAction(newVersion)"
            >
              创建新版本
            </ElButton>
            <ElButton v-else type="primary" :disabled="locked || !canPublish" @click="runAction(publish)">
              发布
            </ElButton>
          </template>
        </DetailHeader>

        <ElAlert
          v-if="isPublished"
          type="success"
          show-icon
          :closable="false"
          :title="`正式内容已锁定，当前 V${sheet.version_number} 为只读版本，如需修改请创建新版本。`"
        />
        <ElAlert v-if="displayError" type="error" show-icon :closable="false" :title="displayError" />

        <div class="sheet-columns">
          <section
            class="min-h-0 min-w-0 flex-col border-1 border-line rounded-8px border-solid bg-surface"
            aria-label="合同内容"
          >
            <header class="min-h-44px flex-y-center gap-12px border-b-1 border-line border-solid px-16px">
              <h2 class="text-15px font-600">合同内容</h2>
              <span class="text-secondary" aria-live="polite">{{ editHint }}</span>
              <ElButton
                v-if="editable && selectedSavedCell && originalPreview && !previewError"
                class="ml-auto"
                link
                type="primary"
                data-testid="sheet-display-restore"
                :disabled="busy"
                :title="
                  restoredCells.has(selectedCell) ? undefined : `恢复 ${selectedCell} 的原始内容或公式，保存后生效`
                "
                @click="toggleCellRestore"
              >
                {{ restoreText }}
              </ElButton>
            </header>
            <div
              class="min-h-0 flex-1 overflow-auto px-12px pb-24px"
              data-testid="sheet-preview"
              :aria-busy="previewLoading"
            >
              <div v-if="previewError" class="flex-y-center gap-12px py-16px" role="alert">
                <span class="text-danger">{{ previewError }}</span>
                <ElButton :disabled="previewLoading" @click="refreshOriginalPreview()">重试</ElButton>
              </div>
              <PurchaseSheetOriginalPreview
                v-else-if="originalPreview"
                :preview="originalPreview"
                :changes="editable ? cellChanges : null"
                :disabled="busy || previewLoading"
                :restored-cells="restoredCells"
                :selected-cell="selectedCell"
                @edit="changeCell"
                @select-cell="selectedCell = $event"
              />
              <p v-else class="py-16px text-secondary">正在加载采购表…</p>
            </div>
          </section>

          <aside class="min-h-0 flex-col gap-12px overflow-auto" aria-label="采购表信息">
            <PagePanel title="合同资料"><SheetFacts :sheet="sheet" /></PagePanel>
            <PagePanel title="盖章和图片">
              <div class="flex-col gap-12px" data-testid="sheet-images">
                <p v-if="autoSeal">甲方盖章：原版 Excel 自动带章</p>
                <template v-else>
                  <ImageField
                    label="甲方盖章"
                    noun="盖章"
                    :uploaded="Boolean(sheet.seal_image)"
                    :src="sealImage"
                    :editable="editable"
                    :disabled="locked"
                    @upload="file => runAction(() => uploadSealImage(file))"
                    @remove="runAction(removeSealImage)"
                  />
                  <ImageField
                    v-if="sheet.content_snapshot.show_image !== false && representativeImageLine"
                    label="产品图片"
                    noun="图片"
                    :uploaded="hasRepresentativeImage"
                    :src="lineImage"
                    :editable="editable"
                    :disabled="locked"
                    @upload="file => runAction(() => uploadLineImage(file))"
                    @remove="runAction(removeLineImage)"
                  />
                </template>
              </div>
            </PagePanel>
            <PagePanel v-if="packaging && sheet.print_files?.length" title="唛头 / 印刷附件">
              <PrintFiles :sheet="sheet" />
            </PagePanel>
          </aside>
        </div>
      </div>
      <PurchaseSheetPublishConfirm
        v-model="publishVisible"
        :sheet-number="sheet.sheet_number"
        :version="sheet.version_number"
        :supplier-name="sheet.supplier_name_snapshot"
        :template-name="sheet.template_name"
        :amount="amount"
        :line-count="sheet.content_snapshot.lines.length"
        :has-seal="Boolean(sheet.seal_image)"
        :auto-seal="autoSeal"
        :publishing="publishing"
        :error="publishError"
        :blocked="publishBlocked"
        @confirm="confirmPublish"
      />
    </section>
    <template #actions><ElButton @click="back">返回列表</ElButton></template>
  </PageState>
</template>

<style scoped lang="scss">
.sheet-columns {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 1fr) 280px;
  gap: 12px;
  min-height: 0;
}
</style>
