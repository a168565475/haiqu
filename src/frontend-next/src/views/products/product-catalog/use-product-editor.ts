import { computed, nextTick, onBeforeUnmount, ref } from 'vue';
import type { InputInstance } from 'element-plus';
import { fetchProductCatalogEditor, productCatalogError } from '@/api/productCatalog';
import { useAuthStore } from '@/stores/auth';
import type {
  ProductCatalogDraftRow,
  ProductCatalogEditorRow,
  ProductCatalogName,
  ProductCatalogOptions,
  VersionedProductCatalogEditor
} from '@/types/productCatalog';
import { useConfirm } from '../shared/use-confirm';
import { emptyDraft, rowInput, toDraft } from './draft';

const ROWS_PER_PAGE = 50;

/** 右侧当前品名：整组产品一次读完，在本页改，点保存才提交 */
export function useProductEditor() {
  const auth = useAuthStore();
  const can = (action: string) => computed(() => auth.hasPermission(`product_catalog.${action}_productcatalog`));
  const canView = can('view');
  const canAdd = can('add');
  const canChange = can('change');

  const options = ref<ProductCatalogOptions>();
  const category = ref('');
  const names = ref<ProductCatalogName[]>([]);
  const selected = ref<ProductCatalogName>();
  const newName = ref(false);
  const draftName = ref('');
  const products = ref<ProductCatalogDraftRow[]>([]);
  const baselineName = ref('');
  const baselineProducts = ref<ProductCatalogEditorRow[]>([]);
  const baseline = ref('');
  const etag = ref('');
  const currentPage = ref(1);
  const productsLoading = ref(false);
  const saving = ref(false);
  const deleting = ref(false);
  const categoryBusy = ref(false);
  const productsError = ref('');
  const saveError = ref('');
  const versionWarning = ref('');
  const nameInput = ref<InputInstance>();
  const { confirming, confirmAction } = useConfirm();
  let sequence = 0;

  const navigationLocked = computed(() => saving.value || deleting.value || confirming.value || categoryBusy.value);
  const editorOpen = computed(() => newName.value || Boolean(selected.value));
  const canEdit = computed(() => (newName.value ? canAdd.value : canChange.value));
  const editorDisabled = computed(
    () => navigationLocked.value || productsLoading.value || Boolean(productsError.value)
  );
  const canCreateRow = computed(() => canAdd.value && (newName.value || canChange.value));
  const totalPages = computed(() => Math.max(1, Math.ceil(products.value.length / ROWS_PER_PAGE)));
  const visibleProducts = computed(() =>
    products.value.slice((currentPage.value - 1) * ROWS_PER_PAGE, currentPage.value * ROWS_PER_PAGE)
  );
  const signature = () => JSON.stringify({ name: draftName.value, products: products.value.map(rowInput) });
  const hasUnsavedChanges = computed(
    () => editorOpen.value && (newName.value || (baseline.value !== '' && signature() !== baseline.value))
  );

  async function canLeave(): Promise<boolean> {
    if (navigationLocked.value) return false;
    if (!hasUnsavedChanges.value) return true;
    return confirmAction('当前品名有未保存的修改，是否放弃并离开？', '未保存的修改', '放弃修改');
  }

  function resetDetail() {
    sequence += 1;
    selected.value = undefined;
    newName.value = false;
    draftName.value = '';
    products.value = [];
    baselineName.value = '';
    baselineProducts.value = [];
    baseline.value = '';
    etag.value = '';
    currentPage.value = 1;
    productsLoading.value = false;
    productsError.value = '';
    saveError.value = '';
    versionWarning.value = '';
  }

  function checkEditor({ data }: VersionedProductCatalogEditor, id?: string) {
    const matches =
      (!id || data.name.id === id) &&
      data.name.category_id === category.value &&
      data.products.every(product => product.name_id === data.name.id);
    if (!matches) throw new Error('返回的产品档案与当前品名不一致，请重新读取。');
  }

  /** 当前内容算作“没改过” */
  function markUnchanged() {
    baselineName.value = draftName.value;
    baselineProducts.value = products.value.map(rowInput);
    baseline.value = signature();
  }

  function applyEditor(result: VersionedProductCatalogEditor) {
    const { name } = result.data;
    selected.value = { ...name };
    newName.value = false;
    draftName.value = name.name;
    products.value = result.data.products.map(toDraft);
    markUnchanged();
    etag.value = result.etag;
    versionWarning.value = result.etag ? '' : '未取得品名编辑版本，请重新读取后再保存。';
    productsError.value = '';
    saveError.value = '';
    currentPage.value = Math.min(currentPage.value, totalPages.value);
    names.value = names.value.some(item => item.id === name.id)
      ? names.value.map(item => (item.id === name.id ? { ...name } : item))
      : [...names.value, { ...name }];
  }

  async function loadEditor(item: ProductCatalogName) {
    sequence += 1;
    const request = sequence;
    selected.value = item;
    draftName.value = item.name;
    productsLoading.value = true;
    productsError.value = '';
    try {
      const result = await fetchProductCatalogEditor(item.id);
      if (request !== sequence) return;
      checkEditor(result, item.id);
      applyEditor(result);
    } catch (error) {
      if (request === sequence) productsError.value = productCatalogError(error);
    } finally {
      if (request === sequence) productsLoading.value = false;
    }
  }

  function bindNameInput(instance: unknown) {
    nameInput.value = (instance as InputInstance | null) ?? undefined;
  }

  async function openNewName() {
    resetDetail();
    newName.value = true;
    await nextTick();
    nameInput.value?.focus();
  }

  function startProduct() {
    if (!canCreateRow.value || editorDisabled.value) return;
    products.value.push(emptyDraft());
    currentPage.value = totalPages.value;
  }

  function updateProduct(row: ProductCatalogDraftRow) {
    if (!canEdit.value || editorDisabled.value) return;
    products.value = products.value.map(item => (item.key === row.key ? row : item));
  }

  function removeProduct(key: string) {
    if (!canEdit.value || editorDisabled.value) return;
    saveError.value = '';
    products.value = products.value.filter(item => item.key !== key);
    currentPage.value = Math.min(currentPage.value, totalPages.value);
  }

  function changePage(page: number) {
    if (!navigationLocked.value && page >= 1 && page <= totalPages.value) currentPage.value = page;
  }

  /** 翻到第 index 条所在的页，让人看到出错的那行 */
  function showRow(index: number) {
    currentPage.value = Math.floor(index / ROWS_PER_PAGE) + 1;
  }

  onBeforeUnmount(() => {
    sequence += 1;
  });

  return {
    canView,
    canAdd,
    canChange,
    canEdit,
    canCreateRow,
    options,
    category,
    names,
    selected,
    newName,
    draftName,
    products,
    baselineName,
    baselineProducts,
    etag,
    currentPage,
    totalPages,
    visibleProducts,
    productsLoading,
    saving,
    deleting,
    categoryBusy,
    productsError,
    saveError,
    versionWarning,
    nameInput,
    navigationLocked,
    editorOpen,
    editorDisabled,
    hasUnsavedChanges,
    confirmAction,
    canLeave,
    resetDetail,
    checkEditor,
    markUnchanged,
    applyEditor,
    loadEditor,
    bindNameInput,
    openNewName,
    startProduct,
    updateProduct,
    removeProduct,
    changePage,
    showRow
  };
}

export type ProductEditor = ReturnType<typeof useProductEditor>;
