import { computed, ref } from 'vue';
import { useAuthStore } from '@/stores/auth';
import type { BomDetail, BomSectionInput, VersionedBom } from '@/types/bom';
import { withFixedSections } from '../bomEditorHelpers';
import { groupComponents } from './component-order';

/** 编辑中的整单 BOM：服务器版本、本地明细、当前分区和各类权限 */
export function useBomDocument() {
  const authStore = useAuthStore();

  const bom = ref<BomDetail | null>(null);
  const etag = ref('');
  const sections = ref<BomSectionInput[]>([]);
  // 已保存明细删除后先记录；保存时后端按“提交中缺失的明细编号”删除数据库记录
  const pendingDeletedLineIds = ref(new Set<string>());
  const quantityReason = ref('');
  let savedSections = '';

  const activeEditorTab = ref<'product' | 'materials'>('materials');
  const activeSectionIndex = ref(0);
  const selectedLineIndex = ref(-1);
  const activeSection = computed(() => sections.value[activeSectionIndex.value] || null);

  // 同一时间只允许一种写操作
  const saving = ref(false);
  const verifying = ref(false);
  const syncingQuantity = ref(false);
  const checkingHardwareWeights = ref(false);
  const writing = computed(
    () => saving.value || verifying.value || checkingHardwareWeights.value || syncingQuantity.value
  );

  const canEdit = computed(() => authStore.hasPermission('boms.change_bom'));
  const canVerify = computed(() => authStore.hasPermission('boms.verify_bom') && bom.value?.status !== 'VERIFIED');
  const canSync = computed(() => authStore.moduleCan('access_control.sync_bomquantity', 'boms.change_bom'));
  const canMaintainLegacyMaterial = computed(
    () =>
      authStore.hasPermission('material_catalog.view_materialcatalog') &&
      authStore.hasPermission('products.add_rawmaterialinformation')
  );
  const canAddCatalogName = computed(
    () =>
      canEdit.value &&
      (authStore.hasPermission('material_catalog.add_materialcatalog') || canMaintainLegacyMaterial.value)
  );
  const canEditCatalogAttributes = computed(
    () => authStore.hasPermission('material_catalog.change_materialcatalog') || canMaintainLegacyMaterial.value
  );

  /** 用服务器返回的整单替换本地内容，尽量停在原来的分区和行 */
  function applyVersioned(result: VersionedBom) {
    const selectedId = activeSection.value?.lines[selectedLineIndex.value]?.id;
    if (bom.value?.id !== result.data.id) selectedLineIndex.value = -1;
    bom.value = result.data;
    if (!quantityReason.value && result.data.quantity_difference_reason) {
      quantityReason.value = result.data.quantity_difference_reason;
    }
    etag.value = result.etag;
    sections.value = withFixedSections(result.data.sections);
    sections.value.forEach(groupComponents);
    savedSections = JSON.stringify(sections.value);
    pendingDeletedLineIds.value.clear();
    activeSectionIndex.value = Math.min(activeSectionIndex.value, Math.max(0, sections.value.length - 1));
    if (selectedLineIndex.value >= 0 && selectedId) {
      selectedLineIndex.value = activeSection.value?.lines.findIndex(line => line.id === selectedId) ?? -1;
    }
  }

  /** 本地明细与上次读取或保存的内容不同 */
  const hasUnsavedLines = () => savedSections !== JSON.stringify(sections.value);

  function selectEditorTab(tab: 'product' | 'materials') {
    activeEditorTab.value = tab;
  }

  /** 校验不通过时直接切到出问题的分区 */
  function showSection(index: number) {
    activeSectionIndex.value = index;
    selectEditorTab('materials');
  }

  return {
    bom,
    etag,
    sections,
    pendingDeletedLineIds,
    quantityReason,
    activeEditorTab,
    activeSectionIndex,
    selectedLineIndex,
    activeSection,
    saving,
    verifying,
    syncingQuantity,
    checkingHardwareWeights,
    writing,
    canEdit,
    canVerify,
    canSync,
    canAddCatalogName,
    canEditCatalogAttributes,
    applyVersioned,
    hasUnsavedLines,
    selectEditorTab,
    showSection
  };
}

export type BomDocument = ReturnType<typeof useBomDocument>;
