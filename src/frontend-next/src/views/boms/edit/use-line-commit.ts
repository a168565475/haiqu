import { computed, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { previewBomMaterialFlow } from '@/api/boms';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { manualTubeMetricError } from '../bomEditorHelpers';
import { useHardwareWeightPreview } from '../useHardwareWeightPreview';
import { useTubeFormulaPreview } from '../useTubeFormulaPreview';
import { apiError } from './bom-request';
import { normalizeTubeCutPieceCount, syncCuttingValues } from './cutting-lines';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';
import type { FabricSources } from './use-fabric-sources';
import type { LineValidation } from './use-line-validation';

function pipeMaterialAttributeKey(line: BomLineInput) {
  return JSON.stringify([
    line.material.trim(),
    line.tube_diameter.trim(),
    line.tube_thickness.trim(),
    line.tube_shape.trim()
  ]);
}

function materialFlowInput(section: BomSectionInput, line: BomLineInput, orderQuantity: string) {
  if (section.section_type !== 'PROFILE') {
    return { kind: 'FABRIC' as const, order_quantity: orderQuantity, unit_consumption: line.unit_consumption };
  }
  return {
    kind: 'PIPE' as const,
    order_quantity: orderQuantity,
    cutting_length_mm: line.length_value,
    pieces_per_product: line.unit_consumption,
    pieces_per_bar: line.tube_cut_piece_count,
    purchase_allowance_mode: line.purchase_allowance_mode || undefined,
    purchase_allowance_rule: line.purchase_allowance_rule || undefined,
    purchase_allowance_custom_bar_count: line.purchase_allowance_custom_bar_count,
    source_purchase_allowance_percent: line.source_purchase_allowance_percent || undefined,
    source_raw_bar_length_m: line.source_raw_bar_length_m || undefined
  };
}

/** 把编辑中的一行核算、检查后写回表格。任何一步不通过都留在编辑窗口 */
export function useLineCommit(parts: {
  document: BomDocument;
  editing: EditingLine;
  sources: FabricSources;
  validation: LineValidation;
}) {
  const { bom, sections, selectedLineIndex } = parts.document;
  const { lineDrawerVisible, editingSectionIndex, editingLineIndex, editingLineDraft, editingLineIsNew } =
    parts.editing;
  const { editingSection } = parts.editing;
  const { syncCuttingSourceAttributes } = parts.sources;
  const { draftFieldError } = parts.validation;
  const calculatingLine = ref(false);

  const tubeFormulaPreview = useTubeFormulaPreview(
    editingLineDraft,
    computed(() => lineDrawerVisible.value && editingSection.value?.section_type === 'PROFILE'),
    apiError
  );
  const hardwareWeightPreview = useHardwareWeightPreview(
    editingLineDraft,
    computed(() => lineDrawerVisible.value && editingSection.value?.title === '五金件'),
    apiError
  );

  watch(
    () => [
      lineDrawerVisible.value,
      editingSection.value?.section_type,
      editingLineDraft.value,
      editingLineDraft.value?.tube_shape,
      editingLineDraft.value?.material,
      editingLineDraft.value?.tube_diameter,
      editingLineDraft.value?.tube_thickness
    ],
    () => {
      const line = editingLineDraft.value;
      if (!lineDrawerVisible.value || editingSection.value?.section_type !== 'PROFILE' || !line) return;
      const original = editingSection.value.lines[editingLineIndex.value];
      // 参数改动后不再展示旧规格；保存 BOM 时由后端按当前参数同步原料关联
      if (original && pipeMaterialAttributeKey(original) !== pipeMaterialAttributeKey(line)) line.specification = '';
    }
  );

  async function calculateHardware() {
    calculatingLine.value = true;
    try {
      return await hardwareWeightPreview.calculate();
    } finally {
      calculatingLine.value = false;
    }
  }

  async function calculateTube(line: BomLineInput) {
    if (!(await tubeFormulaPreview.calculate())) {
      ElMessage.warning('管材参数已变化，请重新应用修改。');
      return false;
    }
    const manualError = manualTubeMetricError(line);
    if (manualError) ElMessage.warning(manualError);
    return !manualError;
  }

  /** 由后端按订单数量核算用量，期间内容变了就要重新应用 */
  async function calculateFlow(section: BomSectionInput, line: BomLineInput) {
    const draftSnapshot = JSON.stringify(line);
    calculatingLine.value = true;
    try {
      await previewBomMaterialFlow(materialFlowInput(section, line, String(bom.value?.order_quantity || '')));
      const unchanged =
        lineDrawerVisible.value && line === editingLineDraft.value && draftSnapshot === JSON.stringify(line);
      if (!unchanged) ElMessage.warning('核算期间内容已变化，请重新应用修改。');
      return unchanged;
    } catch (error) {
      ElMessage.error(apiError(error, '数量核算失败，请重试。'));
      return false;
    } finally {
      calculatingLine.value = false;
    }
  }

  async function calculateQuantities(section: BomSectionInput, line: BomLineInput) {
    const isTube = section.section_type === 'PROFILE';
    if (!isTube && section.title !== '面料类') return true;
    if (isTube && !(await calculateTube(line))) return false;
    // 等待期间弹窗可能已关闭或换行
    const current = editingLineDraft.value;
    return Boolean(current) && calculateFlow(section, current!);
  }

  function normalizeDraft(section: BomSectionInput, line: BomLineInput) {
    if (section.title === '面料类' && !line.material_catalog_id) line.unit = '米';
    if (section.title === '裁剪明细') {
      if (!line.component_kind) syncCuttingValues(line, bom.value?.order_quantity);
      syncCuttingSourceAttributes(line);
    }
    if (section.section_type === 'PROFILE') normalizeTubeCutPieceCount(line);
  }

  function writeBack(section: BomSectionInput, line: BomLineInput) {
    const index = editingLineIndex.value;
    if (editingLineIsNew.value) {
      if (index < 0 || index > section.lines.length) {
        ElMessage.error('新增用料的位置已变化，请关闭弹出层后重试。');
        return false;
      }
      section.lines.splice(index, 0, { ...line });
      editingLineIsNew.value = false;
      return true;
    }
    if (!section.lines[index]) {
      ElMessage.error('当前用料明细已不存在，请关闭弹出层后刷新页面。');
      return false;
    }
    Object.assign(section.lines[index], line);
    return true;
  }

  /** 没填完也先记进表格，备注、图片这些已填的不用重来；确认 BOM 前再补 */
  function keepUnfinished(section: BomSectionInput, draft: BomLineInput, reason: string) {
    if (!writeBack(section, draft)) return null;
    selectedLineIndex.value = editingLineIndex.value;
    ElMessage.warning(`${reason ? `${reason.replace(/。$/, '')}。` : ''}已先记下，确认 BOM 前补全就行。`);
    return { section, lineIndex: editingLineIndex.value, unfinished: true };
  }

  async function commitLineDrawer() {
    if (calculatingLine.value) return null;
    const section = sections.value[editingSectionIndex.value];
    const draft = editingLineDraft.value;
    if (!draft || !section) {
      ElMessage.error('当前用料明细已不存在，请关闭弹出层后刷新页面。');
      return null;
    }
    if (!String(draft.part_name ?? '').trim()) return keepUnfinished(section, draft, '还没选品名');
    if (section.title === '裁剪明细') syncCuttingSourceAttributes(draft);
    if (section.title === '五金件') {
      const calculated = await calculateHardware();
      if (!lineDrawerVisible.value || !editingLineDraft.value) return null;
      if (!calculated) return keepUnfinished(section, draft, hardwareWeightPreview.error.value);
    }
    const fieldError = draftFieldError(section, editingLineDraft.value!, editingLineIndex.value);
    if (fieldError) return keepUnfinished(section, editingLineDraft.value!, fieldError);
    if (!(await calculateQuantities(section, editingLineDraft.value!)) || !editingLineDraft.value) return null;
    normalizeDraft(section, editingLineDraft.value);
    if (!writeBack(section, editingLineDraft.value)) return null;
    selectedLineIndex.value = editingLineIndex.value;
    return { section, lineIndex: editingLineIndex.value, unfinished: false };
  }

  return { calculatingLine, tubeFormulaPreview, hardwareWeightPreview, commitLineDrawer };
}
