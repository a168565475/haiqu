import { ref } from 'vue';
import { bomCatalogCategories } from '@/components/products/materialSelection';
import type RawMaterialManagementView from '@/views/products/RawMaterialManagementView.vue';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';

/** 「维护配置」：在 BOM 里直接维护当前品名，关闭后刷新选项 */
export function useMaterialMaintenance(
  { activeSection, selectedLineIndex }: BomDocument,
  { lineDrawerVisible, editingSection, editingLineDraft }: EditingLine
) {
  const materialMaintenanceVisible = ref(false);
  const materialMaintenanceView = ref<InstanceType<typeof RawMaterialManagementView>>();
  const materialMaintenanceCategory = ref('');
  const maintenanceCatalogId = ref<string>();
  const maintenanceCatalogName = ref<string>();
  const catalogRefreshKey = ref(0);

  async function beforeMaterialMaintenanceClose(done: () => void) {
    const view = materialMaintenanceView.value;
    if (!view || (await view.canLeave())) done();
  }

  function openMaterialMaintenance() {
    const section = lineDrawerVisible.value ? editingSection.value : activeSection.value;
    const category = section && bomCatalogCategories[section.title];
    if (!category) return;
    const line = lineDrawerVisible.value ? editingLineDraft.value : section.lines[selectedLineIndex.value];
    materialMaintenanceCategory.value = category;
    maintenanceCatalogId.value = line?.material_catalog_archived ? undefined : line?.material_catalog_id || undefined;
    maintenanceCatalogName.value = line?.part_name.trim() || undefined;
    materialMaintenanceVisible.value = true;
  }

  return {
    materialMaintenanceVisible,
    materialMaintenanceView,
    materialMaintenanceCategory,
    maintenanceCatalogId,
    maintenanceCatalogName,
    catalogRefreshKey,
    beforeMaterialMaintenanceClose,
    openMaterialMaintenance
  };
}
