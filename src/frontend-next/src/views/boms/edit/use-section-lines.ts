import { computed, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { changeComponentKind, isPartChild } from '@/utils/bomComposition';
import type { BomLineInput } from '@/types/bom';
import { blankLine } from '../bomEditorHelpers';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';
import type { LineDrawer } from './use-line-drawer';
import type { LineImages } from './use-line-images';
import type { ReferenceOptions } from './use-reference-options';

/** 分区页签的显示顺序和名称 */
const navigation = [
  { label: '型材', title: '管材类' },
  { label: '五金', title: '五金件' },
  { label: '塑料', title: '塑料件类' },
  { label: '面料', title: '面料类' },
  { label: '裁剪明细', title: '裁剪明细' },
  { label: '辅料', title: '辅料类' },
  { label: '包材', title: '包材类' }
];

/** 新增行的默认单位 */
const defaultUnits: Record<string, string> = { 管材类: '根', 面料类: '米' };

/** 分区切换，以及当前分区里增加、删除、切换部位和裁片 */
export function useSectionLines(parts: {
  document: BomDocument;
  editing: EditingLine;
  images: LineImages;
  drawer: LineDrawer;
  references: ReferenceOptions;
}) {
  const { document, editing, images, drawer, references } = parts;
  const { bom, sections, activeSection, activeSectionIndex, selectedLineIndex, pendingDeletedLineIds } = document;
  const { canEdit, canAddCatalogName, showSection } = document;
  const { editingLineDraft, editingSection, editingCatalogMode } = editing;
  const { imagesBusy, cleanupDraftImages } = images;
  const { openLineDrawer } = drawer;
  const { ensureEditorReferenceOptions, tubeCoatingColors, loadCoatingColors } = references;

  const sectionTabs = computed(() =>
    navigation.flatMap(({ label, title }) => {
      const index = sections.value.findIndex(section => section.title === title);
      return index < 0 ? [] : [{ label, index, count: sections.value[index].lines.length }];
    })
  );
  const isCuttingSection = computed(() => activeSection.value?.title === '裁剪明细');
  watch(isCuttingSection, value => {
    if (value) ensureEditorReferenceOptions();
  });

  const materialReferenceHint = computed(() => {
    if (activeSection.value?.lines.some(line => line.material_catalog_archived)) {
      return bom.value?.status === 'VERIFIED'
        ? '复制后如有档案已归档，请重新选档'
        : '档案已归档，请重新选档。请在「待核选档」核对原规格和单位';
    }
    if (isCuttingSection.value) {
      return '按部位维护裁片组成、裁剪原料及数量；部位和裁片分别选择单位，用量按整数填写';
    }
    if (!canAddCatalogName.value) return '选择当前品名的属性和数量单位';
    return ['面料类', '辅料类', '包材类'].includes(activeSection.value?.title || '')
      ? '品名无匹配时，先选模板再按回车新增并选中'
      : '品名无匹配时，按回车新增并选中';
  });

  function selectSection(index: number) {
    if (activeSectionIndex.value !== index) selectedLineIndex.value = -1;
    showSection(index);
    const section = sections.value[index];
    // 没有关联档案的旧明细才需要生产维护选项
    if (!section?.lines.some(line => line.id && !line.material_catalog_id)) return;
    if (section.title === '辅料类' || section.title === '面料类') ensureEditorReferenceOptions();
    if (section.title === '五金件' && !tubeCoatingColors.value.length) loadCoatingColors();
  }

  function addCatalogLine() {
    if (!canEdit.value || !activeSection.value) return;
    const emptyIndex = activeSection.value.lines.findIndex(
      line => !line.id && !line.part_name && !line.material_catalog_id
    );
    if (emptyIndex >= 0) selectedLineIndex.value = emptyIndex;
    else {
      activeSection.value.lines.push({
        ...blankLine(defaultUnits[activeSection.value.title]),
        ...(activeSection.value.section_type === 'PROFILE' ? { purchase_allowance_mode: 'AUTO' as const } : {})
      });
      selectedLineIndex.value = activeSection.value.lines.length - 1;
    }
    if (activeSection.value.title === '面料类' && !activeSection.value.lines[selectedLineIndex.value]!.unit) {
      activeSection.value.lines[selectedLineIndex.value]!.unit = '米';
    }
    if (activeSection.value.title === '裁剪明细') {
      const line = activeSection.value.lines[selectedLineIndex.value]!;
      if (!line.component_kind && !line.id && !line.part_name) changeComponentKind(line, 'CUT_PIECE');
    }
    openLineDrawer(selectedLineIndex.value);
    editingCatalogMode.value = true;
  }

  async function requestComponentType(line: BomLineInput, kind: 'SEWN_PART' | 'CUT_PIECE') {
    if (!canEdit.value || line.component_kind === kind || !['SEWN_PART', 'CUT_PIECE'].includes(kind)) return;
    const section = line === editingLineDraft.value ? editingSection.value : activeSection.value;
    if (line.component_kind === 'SEWN_PART' && section?.lines.some(piece => isPartChild(piece, line))) {
      ElMessage.warning('该部位已有裁片，请先调整裁片的所属部位后再切换类型。');
      return;
    }
    if (line.id || line.part_name || line.material_catalog_id) {
      try {
        await ElMessageBox.confirm(
          '切换类型后需重新核对单位和组成数量；改为部位将清除所属部位关联。来源原料、品名、尺寸、图片和备注保留。',
          '切换类型',
          { type: 'warning', confirmButtonText: '确认切换', cancelButtonText: '取消' }
        );
      } catch (action) {
        if (action === 'cancel' || action === 'close') return;
        throw action;
      }
    }
    changeComponentKind(line, kind);
  }

  async function removeLine(index: number) {
    if (!canEdit.value || !activeSection.value) return;
    const targetSection = activeSection.value;
    const targetLine = targetSection.lines[index];
    if (!targetLine) return;
    if (imagesBusy.value) {
      ElMessage.warning('图片正在处理，请完成后再删除当前行。');
      return;
    }
    try {
      const children =
        targetLine.component_kind === 'SEWN_PART'
          ? targetSection.lines.filter(line => isPartChild(line, targetLine))
          : [];
      await ElMessageBox.confirm(
        children.length ? `确定删除该部位及其 ${children.length} 种裁片吗？` : '确定删除这条用料明细吗？',
        '删除用料',
        {
          type: 'warning',
          confirmButtonText: '删除',
          cancelButtonText: '取消'
        }
      );
      const failedIds: string[] = [];
      const selectedLine = targetSection.lines[selectedLineIndex.value];
      for (const line of [...children, targetLine]) {
        // 每次删除暂存图片都会更新版本号，只能逐行处理
        // eslint-disable-next-line no-await-in-loop
        if (!line.id) failedIds.push(...(await cleanupDraftImages(line.draft_images || [])));
        if (line.id) pendingDeletedLineIds.value.add(line.id);
        const currentIndex = targetSection.lines.indexOf(line);
        if (currentIndex >= 0) targetSection.lines.splice(currentIndex, 1);
      }
      selectedLineIndex.value = selectedLine ? targetSection.lines.indexOf(selectedLine) : -1;
      ElMessage.success(
        targetLine.id ? '该明细已标记删除，点击“保存草稿”后将从数据库删除。' : '新增明细已移除，保存时不会写入数据库。'
      );
      if (failedIds.length) ElMessage.warning('当前行已删除；部分暂存图片未能立即清理，系统会在过期后自动回收。');
    } catch {
      // 用户取消删除时不做处理。
    }
  }

  return {
    sectionTabs,
    isCuttingSection,
    materialReferenceHint,
    selectSection,
    addCatalogLine,
    requestComponentType,
    removeLine
  };
}
