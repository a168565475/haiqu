import { computed, onBeforeUnmount, ref, shallowRef } from 'vue';
import type { ComponentPublicInstance } from 'vue';
import { fetchMaterialCatalog, materialCatalogError } from '@/api/materialCatalog';
import { useAuthStore } from '@/stores/auth';
import type { MaterialCatalog, MaterialCatalogOptions, VersionedMaterialCatalog } from '@/types/materialCatalog';
import { useConfirm } from '../shared/use-confirm';
import { serializeDraft } from './draft';

export interface AttributeEditor {
  flushDraft: () => Promise<boolean>;
  hasPendingEdit: () => boolean;
}

/** 右侧正在编辑的品名：内容、版本、未保存判断 */
export function useCatalogDetail(props: { fixedCategory?: string }) {
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('material_catalog.view_materialcatalog'));
  // 原来能维护原料信息的人，也能维护品名
  const canMaintainLegacyMaterial = computed(
    () => canView.value && auth.hasPermission('products.add_rawmaterialinformation')
  );
  const canAdd = computed(
    () => auth.hasPermission('material_catalog.add_materialcatalog') || canMaintainLegacyMaterial.value
  );
  const canChange = computed(
    () => auth.hasPermission('material_catalog.change_materialcatalog') || canMaintainLegacyMaterial.value
  );

  const definitions = ref<MaterialCatalogOptions>();
  const catalog = ref<MaterialCatalog>();
  const selectedId = ref('');
  const addingName = ref(false);
  const baseline = ref('');
  const etag = ref('');
  const saving = ref(false);
  const collecting = ref(false);
  const deleting = ref(false);
  const detailLoading = ref(false);
  const detailError = ref('');
  const saveError = ref('');
  const versionWarning = ref('');
  const editorGeneration = ref(0);
  const editors = shallowRef(new Map<string, AttributeEditor>());
  const { confirming, confirmAction } = useConfirm();
  let detailSequence = 0;

  const template = computed(() =>
    definitions.value?.categories
      .find(item => item.key === catalog.value?.category_key)
      ?.templates.find(item => item.key === catalog.value?.template_key)
  );
  const navigationLocked = computed(() => saving.value || collecting.value || deleting.value || confirming.value);
  const canEdit = computed(() => (addingName.value ? canAdd.value : canChange.value));
  const editingDisabled = computed(
    () =>
      navigationLocked.value ||
      detailLoading.value ||
      Boolean(versionWarning.value) ||
      (!addingName.value && !etag.value)
  );
  const hasPendingEditors = computed(() => [...editors.value.values()].some(editor => editor.hasPendingEdit()));
  const hasUnsavedChanges = computed(
    () =>
      Boolean(catalog.value) &&
      (addingName.value || hasPendingEditors.value || serializeDraft(catalog.value!) !== baseline.value)
  );

  function setEditor(key: string, instance: Element | ComponentPublicInstance | null) {
    const editor = instance as unknown as AttributeEditor | null;
    if (editors.value.get(key) === editor || (!editor && !editors.value.has(key))) return;
    const next = new Map(editors.value);
    if (editor) next.set(key, editor);
    else next.delete(key);
    editors.value = next;
  }

  async function canLeave(): Promise<boolean> {
    if (navigationLocked.value) return false;
    if (!hasUnsavedChanges.value) return true;
    return confirmAction('当前品名有未保存的修改，是否放弃并离开？', '未保存的修改', '放弃修改');
  }

  function resetDetail() {
    detailSequence += 1;
    editorGeneration.value += 1;
    selectedId.value = '';
    catalog.value = undefined;
    addingName.value = false;
    baseline.value = '';
    etag.value = '';
    versionWarning.value = '';
    detailError.value = '';
    saveError.value = '';
    detailLoading.value = false;
  }

  function applyDetail(result: VersionedMaterialCatalog) {
    const next = {
      ...result.data,
      values: result.data.values.map(item => ({ ...item })),
      units: result.data.units.map(item => ({ ...item }))
    };
    catalog.value = next;
    selectedId.value = next.id;
    addingName.value = false;
    baseline.value = serializeDraft(next);
    etag.value = result.etag;
    versionWarning.value = result.etag ? '' : '未取得档案版本，请重新读取后再保存。';
    saveError.value = '';
    editorGeneration.value += 1;
  }

  /** 读完返回结果，供左侧清单同步名称；已被新的选择取代时返回 undefined */
  async function readCatalog(id: string) {
    detailSequence += 1;
    const sequence = detailSequence;
    selectedId.value = id;
    detailLoading.value = true;
    detailError.value = '';
    try {
      const result = await fetchMaterialCatalog(id);
      if (sequence !== detailSequence) return undefined;
      if (result.data.id !== id || (props.fixedCategory && result.data.category_key !== props.fixedCategory)) {
        throw new Error('品名与当前分区或所选档案不符，请重新选择。');
      }
      applyDetail(result);
      return result.data;
    } catch (issue) {
      if (sequence === detailSequence) {
        detailError.value = materialCatalogError(issue);
        etag.value = '';
      }
      return undefined;
    } finally {
      if (sequence === detailSequence) detailLoading.value = false;
    }
  }

  onBeforeUnmount(() => {
    detailSequence += 1;
  });

  return {
    canView,
    canAdd,
    canChange,
    canEdit,
    definitions,
    catalog,
    template,
    selectedId,
    addingName,
    etag,
    saving,
    collecting,
    deleting,
    detailLoading,
    detailError,
    saveError,
    versionWarning,
    editorGeneration,
    editors,
    navigationLocked,
    editingDisabled,
    hasPendingEditors,
    hasUnsavedChanges,
    confirmAction,
    setEditor,
    canLeave,
    resetDetail,
    applyDetail,
    readCatalog,
    detailVersion: () => detailSequence
  };
}

export type CatalogDetail = ReturnType<typeof useCatalogDetail>;
