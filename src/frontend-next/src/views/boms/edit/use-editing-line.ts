import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { BomLineInput } from '@/types/bom';
import { tubeCalculations as calculateTubeCalculations } from '../bomEditorHelpers';
import { copyLine } from './line-draft';
import type { BomDocument } from './use-bom-document';
import type { FabricSources } from './use-fabric-sources';

/** 正在编辑的一行：编辑窗口和图片窗口共用同一份副本，应用后才写回表格 */
export function useEditingLine(
  { bom, sections, activeSection, activeSectionIndex, selectedLineIndex }: BomDocument,
  { fabricSourceLines, componentSourceOptions, componentSourceLines, syncCuttingSourceAttributes }: FabricSources
) {
  const lineDrawerVisible = ref(false);
  const editingSectionIndex = ref(-1);
  const editingLineIndex = ref(-1);
  const editingLineDraft = ref<BomLineInput | null>(null);
  const editingLineIsNew = ref(false);
  const editingCatalogMode = ref(false);
  const initialDrawerDraftImageIds = ref<string[]>([]);
  const preserveDrawerDraftImagesOnClose = ref(false);
  const editingSection = computed(() => sections.value[editingSectionIndex.value] || null);
  const editingSourceLines = computed(() =>
    editingLineDraft.value?.component_kind ? componentSourceLines.value : fabricSourceLines.value
  );
  const editingSourceOptions = computed(() =>
    editingLineDraft.value?.component_kind ? componentSourceOptions.value : fabricSourceLines.value
  );
  const editingFabricSourceKey = computed({
    get: () => editingLineDraft.value?.fabric_source_line_id || editingLineDraft.value?.fabric_source_client_key || '',
    set: (key: string) => {
      const draft = editingLineDraft.value;
      if (!draft) return;
      const source = editingSourceOptions.value.find(line => (line.id || line.client_key) === key);
      draft.fabric_source_line_id = source?.id || null;
      draft.fabric_source_client_key = source && !source.id ? source.client_key || null : null;
      syncCuttingSourceAttributes(draft);
    }
  });

  function prepareEditingLine(index: number) {
    const line = activeSection.value?.lines[index];
    if (!line) {
      ElMessage.error('未找到需要操作的用料明细，请刷新页面后重试。');
      return false;
    }
    editingSectionIndex.value = activeSectionIndex.value;
    selectedLineIndex.value = index;
    editingLineIndex.value = index;
    editingLineDraft.value = copyLine(line);
    return true;
  }

  function tubeCalculations(line: BomLineInput) {
    const rows = sections.value.filter(section => section.section_type === 'PROFILE').flatMap(section => section.lines);
    if (line === editingLineDraft.value && editingSection.value) {
      const index = rows.indexOf(editingSection.value.lines[editingLineIndex.value]!);
      if (index < 0) rows.push(line);
      else rows[index] = line;
    }
    return calculateTubeCalculations(line, bom.value, rows);
  }

  return {
    lineDrawerVisible,
    editingSectionIndex,
    editingLineIndex,
    editingLineDraft,
    editingLineIsNew,
    editingCatalogMode,
    initialDrawerDraftImageIds,
    preserveDrawerDraftImagesOnClose,
    editingSection,
    editingSourceLines,
    editingSourceOptions,
    editingFabricSourceKey,
    prepareEditingLine,
    tubeCalculations
  };
}

export type EditingLine = ReturnType<typeof useEditingLine>;
