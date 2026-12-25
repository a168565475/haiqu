import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { isPipeCuttingLine, normalizeTubeCutPieceCount } from './cutting-lines';
import { copyLine, followingLineDraft as createFollowingLine, inheritTubeValues } from './line-draft';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';
import type { FabricSources } from './use-fabric-sources';
import type { LineImages } from './use-line-images';
import type { LineValidation } from './use-line-validation';
import { useLineCommit } from './use-line-commit';
import type { ReferenceOptions } from './use-reference-options';

/** 单行编辑窗口：打开、核算、应用、编辑下一条，以及取消时清理暂存图片 */
export function useLineDrawer(parts: {
  document: BomDocument;
  editing: EditingLine;
  sources: FabricSources;
  images: LineImages;
  validation: LineValidation;
  references: ReferenceOptions;
}) {
  const { editing } = parts;
  const { activeSection, canEdit } = parts.document;
  const { fabricSourceLines, componentSourceOptions, syncCuttingSourceAttributes } = parts.sources;
  const { imagesBusy, imageManagerStandalone, replaceDraftLineImages, cleanupDraftImages } = parts.images;
  const { cuttingQuantities } = parts.validation;
  const { ensureEditorReferenceOptions } = parts.references;
  const {
    lineDrawerVisible,
    editingSectionIndex,
    editingLineIndex,
    editingLineDraft,
    editingLineIsNew,
    editingCatalogMode,
    initialDrawerDraftImageIds,
    preserveDrawerDraftImagesOnClose,
    editingSection,
    editingFabricSourceKey,
    prepareEditingLine,
    tubeCalculations
  } = editing;
  const advancingLineDrawer = ref(false);
  const { calculatingLine, tubeFormulaPreview, hardwareWeightPreview, commitLineDrawer } = useLineCommit(parts);
  let advancingLineUnlockTimer: number | undefined;

  // 来源面料变化后，旧口径裁片的规格和颜色跟着更新
  watch(
    [
      lineDrawerVisible,
      () => editingSection.value?.title,
      editingFabricSourceKey,
      () => editingLineDraft.value?.material_selection,
      fabricSourceLines
    ],
    () => {
      if (lineDrawerVisible.value && editingSection.value?.title === '裁剪明细' && editingLineDraft.value) {
        syncCuttingSourceAttributes(editingLineDraft.value);
      }
    },
    { deep: true }
  );
  // 只有一种面料可选时直接带出
  watch([lineDrawerVisible, () => editingSection.value?.title, editingLineDraft, fabricSourceLines], () => {
    const draft = editingLineDraft.value;
    if (!lineDrawerVisible.value || editingSection.value?.title !== '裁剪明细' || !draft) return;
    if (draft.component_kind || isPipeCuttingLine(draft)) return;
    if (draft.fabric_source_line_id || draft.fabric_source_client_key || fabricSourceLines.value.length !== 1) return;
    const [source] = fabricSourceLines.value;
    const key = source.id || source.client_key;
    if (key) editingFabricSourceKey.value = key;
  });
  const drawerHasNextLine = computed(
    () =>
      Boolean(editingSection.value) &&
      editingLineIndex.value >= 0 &&
      editingLineIndex.value + 1 < (editingSection.value?.lines.length || 0)
  );
  const drawerNextActionLabel = computed(() => (drawerHasNextLine.value ? '保存编辑下一条' : '保存新增下一条'));
  const lineDrawerTitle = computed(() => {
    const sectionTitle = editingSection.value?.title || '用料明细';
    return `${sectionTitle} · 第 ${editingLineIndex.value + 1} 行`;
  });
  const editingLineCalculations = computed(() => {
    if (!editingLineDraft.value) return null;
    const values = tubeCalculations(editingLineDraft.value);
    if (tubeFormulaPreview.supported.value && tubeFormulaPreview.loading.value) {
      return {
        ...values,
        tube_unit_weight_kg: '—',
        long_material_unit_weight_kg: '—',
        long_material_total_weight_kg: '—'
      };
    }
    return values;
  });
  const editingCuttingCalculation = computed(() =>
    editingLineDraft.value ? cuttingQuantities(editingLineDraft.value) : null
  );

  const followingLineDraft = (section: BomSectionInput, current: BomLineInput) =>
    createFollowingLine(section, current, componentSourceOptions.value);

  /** 没有关联档案的旧辅料和面料要读取生产维护选项 */
  function loadLegacyOptions(section: BomSectionInput) {
    if (!editingCatalogMode.value && ['辅料类', '面料类'].includes(section.title)) ensureEditorReferenceOptions();
  }

  /** 新管材默认自动计算采购余量；原表带余量比例的保持不变 */
  function defaultAllowance(section: BomSectionInput, line: BomLineInput) {
    if (section.section_type !== 'PROFILE' || line.id) return;
    if (!line.purchase_allowance_mode && !line.source_purchase_allowance_percent) line.purchase_allowance_mode = 'AUTO';
  }

  function openLineDrawer(index: number) {
    if (!canEdit.value || !activeSection.value) return;
    if (!prepareEditingLine(index) || !editingLineDraft.value) return;
    const line = activeSection.value.lines[index];
    editingCatalogMode.value =
      activeSection.value.section_type === 'PROFILE' ||
      Boolean(!line.id || line.never_finished || line.material_catalog_id);
    if (activeSection.value.title === '裁剪明细') ensureEditorReferenceOptions();
    initialDrawerDraftImageIds.value = (line.draft_images || []).map(image => image.id);
    preserveDrawerDraftImagesOnClose.value = false;
    if (activeSection.value.section_type === 'PROFILE') normalizeTubeCutPieceCount(editingLineDraft.value);
    defaultAllowance(activeSection.value, editingLineDraft.value);
    loadLegacyOptions(activeSection.value);
    editingLineIsNew.value = false;
    lineDrawerVisible.value = true;
  }

  async function discardDrawerSessionDraftImages() {
    const line = editingLineDraft.value;
    if (!preserveDrawerDraftImagesOnClose.value && line && !line.id && line.draft_key) {
      const initialIds = new Set(initialDrawerDraftImageIds.value);
      const addedImages = (line.draft_images || []).filter(image => !initialIds.has(image.id));
      if (addedImages.length) {
        const failedIds = new Set(await cleanupDraftImages(addedImages));
        const keptImages = (line.draft_images || []).filter(image => initialIds.has(image.id));
        replaceDraftLineImages(line.draft_key, keptImages);
        if (failedIds.size) ElMessage.warning('部分暂存图片未能立即清理，系统会在过期后自动回收。');
      }
    }
  }

  async function beforeLineDrawerClose(done: () => void) {
    if (imagesBusy.value) {
      ElMessage.warning('图片正在处理，请完成后再关闭。');
      return;
    }
    await discardDrawerSessionDraftImages();
    done();
  }

  async function cancelLineDrawer() {
    if (imagesBusy.value) {
      ElMessage.warning('图片正在处理，请完成后再取消。');
      return;
    }
    await discardDrawerSessionDraftImages();
    lineDrawerVisible.value = false;
  }

  function resetLineDrawer() {
    if (advancingLineUnlockTimer !== undefined) window.clearTimeout(advancingLineUnlockTimer);
    advancingLineUnlockTimer = undefined;
    advancingLineDrawer.value = false;
    editingSectionIndex.value = -1;
    editingLineIndex.value = -1;
    editingLineDraft.value = null;
    editingLineIsNew.value = false;
    initialDrawerDraftImageIds.value = [];
    preserveDrawerDraftImagesOnClose.value = false;
  }

  /** 从表格直接管理图片时没有打开编辑窗口，关闭图片窗口即结束本行编辑 */
  function resetImageManager() {
    if (imageManagerStandalone.value) resetLineDrawer();
    imageManagerStandalone.value = false;
  }

  async function applyLineDrawer() {
    const committed = await commitLineDrawer();
    if (!committed) return;
    preserveDrawerDraftImagesOnClose.value = true;
    lineDrawerVisible.value = false;
    if (!committed.unfinished) ElMessage.success('当前行修改已应用，请记得保存 BOM 草稿。');
  }

  async function saveAndEditNextLine() {
    const draft = editingLineDraft.value;
    const currentSection = editingSection.value;
    if (!draft || !currentSection) return;
    if (advancingLineDrawer.value) return;
    advancingLineDrawer.value = true;
    try {
      const previous = { ...draft };
      const committed = await commitLineDrawer();
      if (!committed) return;
      const { section, unfinished } = committed;
      const nextLineIndex = committed.lineIndex + 1;
      const nextLine = section.lines[nextLineIndex];
      const nextDraft = nextLine ? copyLine(nextLine) : followingLineDraft(section, draft);
      defaultAllowance(section, nextDraft);
      if (nextLine && section.section_type === 'PROFILE' && !nextDraft.material_catalog_id) {
        inheritTubeValues(nextDraft, previous);
        normalizeTubeCutPieceCount(nextDraft);
      }
      editingLineDraft.value = nextDraft;
      initialDrawerDraftImageIds.value = (nextDraft.draft_images || []).map(image => image.id);
      editingLineIsNew.value = !nextLine;
      editingLineIndex.value = nextLineIndex;
      editingCatalogMode.value =
        section.section_type === 'PROFILE' ||
        Boolean(!nextDraft.id || nextDraft.never_finished || nextDraft.material_catalog_id);
      loadLegacyOptions(section);
      if (unfinished) return;
      ElMessage.success(
        nextLine
          ? '当前行已应用，已进入下一条；完成后请点击顶部“保存草稿”。'
          : '当前行已应用，已新增下一条；完成后请点击顶部“保存草稿”。'
      );
    } finally {
      if (advancingLineUnlockTimer !== undefined) window.clearTimeout(advancingLineUnlockTimer);
      advancingLineUnlockTimer = window.setTimeout(() => {
        advancingLineDrawer.value = false;
        advancingLineUnlockTimer = undefined;
      }, 600);
    }
  }

  onBeforeUnmount(() => window.clearTimeout(advancingLineUnlockTimer));

  return {
    advancingLineDrawer,
    calculatingLine,
    tubeFormulaPreview,
    hardwareWeightPreview,
    drawerNextActionLabel,
    lineDrawerTitle,
    editingLineCalculations,
    editingCuttingCalculation,
    followingLineDraft,
    openLineDrawer,
    beforeLineDrawerClose,
    cancelLineDrawer,
    resetLineDrawer,
    resetImageManager,
    applyLineDrawer,
    saveAndEditNextLine
  };
}

export type LineDrawer = ReturnType<typeof useLineDrawer>;
