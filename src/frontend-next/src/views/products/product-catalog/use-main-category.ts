import { ElMessage, ElMessageBox } from 'element-plus';
import {
  createProductCatalogCategory,
  deleteProductCatalogCategory,
  fetchProductCatalogCategory,
  productCatalogError,
  renameProductCatalogCategory
} from '@/api/productCatalog';
import type { ProductEditor } from './use-product-editor';
import type { ProductNames } from './use-product-names';

export type CategoryAction = 'create' | 'rename' | 'delete';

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
export function useMainCategory(editor: ProductEditor, list: ProductNames) {
  const { options, category, selected, canAdd, canChange, categoryBusy, saveError } = editor;

  async function readCurrent() {
    const current = await fetchProductCatalogCategory(category.value);
    if (!current.etag || current.data.id !== category.value) {
      throw new Error('未取得当前主品类的版本，请刷新后重试。');
    }
    return current;
  }

  async function create() {
    const saved = await createProductCatalogCategory(await askName(''));
    options.value?.categories.push(saved.data);
    category.value = saved.data.id;
    list.clearSearch();
    await list.loadNames();
    return '主品类已保存';
  }

  async function rename() {
    const current = await readCurrent();
    const saved = await renameProductCatalogCategory(current.data.id, await askName(current.data.name), current.etag);
    if (options.value) {
      options.value.categories = options.value.categories.map(item =>
        item.id === current.data.id ? saved.data : item
      );
    }
    list.restoreSearch();
    await list.loadNames(selected.value?.id);
    return '主品类已保存';
  }

  async function remove() {
    const { data, etag } = await readCurrent();
    const message = `确定删除主品类“${data.name}”？有下属品名或业务引用时无法删除。`;
    if (!(await editor.confirmAction(message, '删除主品类', '确认删除'))) return '';
    await deleteProductCatalogCategory(data.id, etag);
    if (options.value) {
      options.value.categories = options.value.categories.filter(item => item.id !== data.id);
      category.value = options.value.categories[0]?.id ?? '';
    }
    list.clearSearch();
    await list.loadNames();
    return '主品类已删除';
  }

  const actions = { create, rename, delete: remove };

  async function manageCategory(action: CategoryAction) {
    const allowed = action === 'create' ? canAdd.value : canChange.value && Boolean(category.value);
    if (!options.value || !allowed || !(await editor.canLeave())) return;
    list.cancelSearch();
    categoryBusy.value = true;
    saveError.value = '';
    try {
      const message = await actions[action]();
      if (message) ElMessage.success(message);
    } catch (error) {
      if (error !== 'cancel' && error !== 'close') saveError.value = productCatalogError(error);
    } finally {
      categoryBusy.value = false;
    }
  }

  return { manageCategory };
}
