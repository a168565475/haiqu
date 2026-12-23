import { computed, ref, watch } from 'vue';
import { applyComponentReferenceSelection } from '@/utils/bomComposition';
import { useAuthStore } from '@/stores/auth';
import { applyMaterialSelection, bomCatalogCategories } from '@/components/products/materialSelection';
import type { BomLineInput } from '@/types/bom';
import type { MaterialCatalog, MaterialSelectionInput } from '@/types/materialCatalog';
import { editableLine as normalizeEditableLine } from '../bomEditorHelpers';
import type { BomDocument } from './use-bom-document';

// 选档和撤销只动档案字段，不回滚员工在本页另改的数量或裁片关联
function catalogFields(line: BomLineInput) {
  const keys = [
    'material_catalog_id',
    'material_catalog_archived',
    'material_selection',
    'part_name',
    'material',
    'specification',
    'unit',
    'raw_material',
    'tube_shape',
    'tube_diameter',
    'tube_thickness',
    'fabric_width',
    'fabric_color_card',
    'fabric_color_code',
    'fabric_color_name',
    'hardware_flow_unit',
    'hardware_color',
    'plastic_color',
    'accessory_color',
    'packaging_color',
    'cutting_color'
  ] as const;
  const sources = Object.entries(line).filter(([key]) => key.startsWith('source_') && key.endsWith('_id'));
  return {
    ...Object.fromEntries(sources),
    ...Object.fromEntries(keys.map(key => [key, line[key]])),
    pending_raw_material: line.pending_raw_material
  };
}

/** 待核选档，以及 AI 导入时新建资料的标记 */
export function usePendingCatalog({ bom, sections, canEdit, writing: pendingCatalogBusy }: BomDocument) {
  const authStore = useAuthStore();
  const pendingCatalogOpen = ref(false);
  const pendingCatalogLines = computed(() => {
    const lines = new Map<string, BomLineInput>();
    if (bom.value?.status !== 'PENDING_CONFIRMATION') return lines;
    const ids = new Set(
      bom.value.sections.flatMap(section =>
        section.lines
          .filter(line => {
            const plan = line.raw_values?.import_plan as { pending_new?: boolean } | undefined;
            return (
              line.material_catalog_archived ||
              (section.title !== '裁剪明细' &&
                !line.component_kind &&
                plan?.pending_new === true &&
                !line.material_catalog_id)
            );
          })
          .map(line => line.id)
      )
    );
    for (const line of sections.value.filter(item => bomCatalogCategories[item.title]).flatMap(item => item.lines)) {
      if (line.id && ids.has(line.id)) lines.set(line.id, line);
    }
    return lines;
  });
  const canReviewCatalog = computed(
    () =>
      canEdit.value &&
      authStore.hasPermission('material_catalog.view_materialcatalog') &&
      pendingCatalogLines.value.size > 0
  );
  const pendingCatalogIds = computed(() => {
    const ids = new Set<string>();
    for (const [id, line] of pendingCatalogLines.value) {
      if (!line.material_catalog_id || line.material_catalog_archived) ids.add(id);
    }
    return ids;
  });

  // 标记只跟随回读的原行：换档或改属性后去掉，撤销可恢复，改数量和备注不影响
  const aiCreatedByLine = computed(() => {
    const details = new Map<string, string[]>();
    const original = new Map(
      bom.value?.sections.flatMap(section =>
        section.lines.filter(line => line.ai_created?.length).map(line => [line.id, line] as const)
      )
    );
    if (!original.size) return details;
    for (const line of sections.value.flatMap(section => section.lines)) {
      const saved = line.id ? original.get(line.id) : undefined;
      const unchanged =
        saved && JSON.stringify(catalogFields(line)) === JSON.stringify(catalogFields(normalizeEditableLine(saved)));
      if (unchanged && saved.ai_created) details.set(saved.id, saved.ai_created);
    }
    return details;
  });
  const beforeCatalogChoice = new Map<string, Partial<BomLineInput>>();

  function choosePendingCatalog(id: string, catalog: MaterialCatalog, selection: MaterialSelectionInput) {
    const line = pendingCatalogLines.value.get(id);
    if (!line || !canReviewCatalog.value || pendingCatalogBusy.value) return;
    if (!beforeCatalogChoice.has(id)) beforeCatalogChoice.set(id, catalogFields(line));
    if (line.component_kind) {
      applyComponentReferenceSelection(line, catalog, selection.attributes);
    } else {
      const specification = line.specification;
      applyMaterialSelection(line, catalog, selection);
      if (catalog.category_key === 'FABRIC_SEMI') line.specification = specification;
    }
  }

  function undoPendingCatalog(id: string) {
    const line = pendingCatalogLines.value.get(id);
    const original = bom.value?.sections.flatMap(section => section.lines).find(row => row.id === id);
    if (!line || !original || !canReviewCatalog.value || pendingCatalogBusy.value) return;
    Object.assign(line, beforeCatalogChoice.get(id) ?? catalogFields(normalizeEditableLine(original)));
    beforeCatalogChoice.delete(id);
  }

  /** 追加品名属性后，其他使用同一版本的草稿行仍然有效；已保存的快照保留原值 */
  function updateCatalogDraftVersions(id: string, previousVersion: string, version: string) {
    for (const line of sections.value.flatMap(section => section.lines)) {
      if (line.material_catalog_id === id && line.material_selection?.catalog_version === previousVersion) {
        line.material_selection.catalog_version = version;
      }
    }
  }

  // 整单换成服务器内容后，之前的选档过程作废
  watch(
    sections,
    () => {
      pendingCatalogOpen.value = false;
      beforeCatalogChoice.clear();
    },
    { flush: 'sync' }
  );

  return {
    pendingCatalogOpen,
    pendingCatalogBusy,
    pendingCatalogLines,
    pendingCatalogIds,
    canReviewCatalog,
    aiCreatedByLine,
    choosePendingCatalog,
    undoPendingCatalog,
    updateCatalogDraftVersions
  };
}

export type PendingCatalog = ReturnType<typeof usePendingCatalog>;
