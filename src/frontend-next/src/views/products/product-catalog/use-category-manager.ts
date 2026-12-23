import { computed, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  createProductCatalogCategory,
  deleteProductCatalogCategory,
  deleteProductCatalogName,
  fetchProductCatalogCategory,
  fetchProductCatalogEditor,
  fetchProductCatalogNames,
  fetchProductCatalogOptions,
  productCatalogError,
  renameProductCatalogCategory
} from '@/api/productCatalog';
import type { ProductCatalogCategory, ProductCatalogName } from '@/types/productCatalog';
import { useConfirm } from '../shared/use-confirm';

async function askName(current: string) {
  const { value } = await ElMessageBox.prompt('主品类名称', current ? '修改主品类名称' : '新增主品类', {
    inputValue: current,
    confirmButtonText: '保存',
    cancelButtonText: '取消',
    closeOnClickModal: false,
    inputValidator: text => (Boolean(text?.trim()) && text.trim().length <= 150) || '请填写不超过 150 字的主品类名称。'
  });
  return value.trim();
}

/** 主品类的新增、改名、删除；改和删之前都重新取一次版本 */
export function useCategoryManager(changed: () => void) {
  const categories = ref<ProductCatalogCategory[]>([]);
  const names = ref<ProductCatalogName[]>([]);
  const loading = ref(false);
  const busy = ref(false);
  const error = ref('');
  const { confirmAction } = useConfirm();
  /** 没有产品的品名在产品表里看不到，只能在这里清掉 */
  const emptyNames = computed(() => names.value.filter(item => !item.product_count));

  async function load() {
    loading.value = true;
    error.value = '';
    try {
      const [options, allNames] = await Promise.all([fetchProductCatalogOptions(), fetchProductCatalogNames({})]);
      categories.value = options.categories;
      names.value = allNames;
    } catch (cause) {
      error.value = productCatalogError(cause);
    } finally {
      loading.value = false;
    }
  }

  /** action 返回空表示用户取消 */
  async function run(action: () => Promise<string>) {
    if (busy.value) return;
    busy.value = true;
    error.value = '';
    try {
      const message = await action();
      if (!message) return;
      ElMessage.success(message);
      changed();
      await load();
    } catch (cause) {
      if (cause !== 'cancel' && cause !== 'close') error.value = productCatalogError(cause);
    } finally {
      busy.value = false;
    }
  }

  async function readCategory(id: string) {
    const current = await fetchProductCatalogCategory(id);
    if (!current.etag) throw new Error('未取得主品类的版本，请刷新后重试。');
    return current;
  }

  const create = () =>
    run(async () => {
      await createProductCatalogCategory(await askName(''));
      return '主品类已保存';
    });

  const rename = (id: string) =>
    run(async () => {
      const { data, etag } = await readCategory(id);
      await renameProductCatalogCategory(id, await askName(data.name), etag);
      return '主品类已保存';
    });

  const remove = (id: string) =>
    run(async () => {
      const { data, etag } = await readCategory(id);
      if (!(await confirmAction(`确定删除主品类“${data.name}”？`, '删除主品类', '删除'))) return '';
      await deleteProductCatalogCategory(id, etag);
      return '主品类已删除';
    });

  const removeName = (item: ProductCatalogName) =>
    run(async () => {
      const { data, etag } = await fetchProductCatalogEditor(item.id);
      if (data.products.length) throw new Error(`“${data.name.name}”下已经有产品，请在产品列表里删除。`);
      if (!(await confirmAction(`确定删除品名“${data.name.name}”？`, '删除品名', '删除'))) return '';
      await deleteProductCatalogName(item.id, etag);
      return '品名已删除';
    });

  return { categories, emptyNames, loading, busy, error, load, create, rename, remove, removeName };
}
