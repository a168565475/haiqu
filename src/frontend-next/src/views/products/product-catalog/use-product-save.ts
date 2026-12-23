import {
  createProductCatalogEditor,
  deleteProductCatalogName,
  fetchProductCatalogEditor,
  productCatalogError,
  productCatalogErrorStatus,
  saveProductCatalogEditor
} from '@/api/productCatalog';
import type { ProductCatalogEditorRow } from '@/types/productCatalog';
import { changedRows } from './draft';
import type { ProductEditor } from './use-product-editor';
import type { ProductNames } from './use-product-names';

/** 保存整组产品、删除整个品名 */
export function useProductSave(editor: ProductEditor, list: ProductNames) {
  const { options, category, names, selected, newName, draftName, products, etag } = editor;
  const { baselineName, baselineProducts, saving, deleting, saveError, versionWarning } = editor;
  const { canAdd, canChange, canEdit, editorOpen, editorDisabled, navigationLocked, hasUnsavedChanges } = editor;

  function countName(categoryId: string, change: number) {
    const group = options.value?.categories.find(item => item.id === categoryId);
    if (group) group.name_count = Math.max(0, group.name_count + change);
  }

  function nameIssue() {
    if (!draftName.value.trim()) return '请输入品名。';
    if (draftName.value.length > 200) return '品名最多 200 个字。';
    if (!newName.value && (!etag.value || versionWarning.value)) {
      return '档案版本已变化或缺失，请重新读取后再保存。';
    }
    return '';
  }

  function removedIds() {
    const remaining = new Set(products.value.map(row => row.id));
    return baselineProducts.value.flatMap(row => (row.id && !remaining.has(row.id) ? [row.id] : []));
  }

  /** 填写有问题时说明原因并返回空 */
  function collectChanges(): ProductCatalogEditorRow[] | undefined {
    saveError.value = nameIssue();
    if (!draftName.value.trim()) editor.nameInput.value?.focus();
    if (saveError.value) return undefined;
    const { rows, issue } = changedRows(products.value, baselineProducts.value, options.value?.units ?? []);
    if (issue) {
      editor.showRow(issue.index);
      saveError.value = issue.message;
    } else if (rows.some(row => !row.id) && !canAdd.value) {
      saveError.value = '没有新增产品权限。';
    }
    return saveError.value ? undefined : rows;
  }

  async function submit(changed: ProductCatalogEditorRow[], removed: string[]) {
    const id = selected.value?.id;
    saving.value = true;
    try {
      const result = id
        ? await saveProductCatalogEditor(
            id,
            { name: draftName.value, products: changed, delete_product_ids: removed },
            etag.value
          )
        : await createProductCatalogEditor({
            category_id: category.value,
            name: draftName.value,
            products: changed
          });
      editor.checkEditor(result, id);
      editor.applyEditor(result);
      if (!id) countName(category.value, 1);
    } catch (error) {
      saveError.value = productCatalogError(error);
      if ([412, 428].includes(productCatalogErrorStatus(error) ?? 0)) versionWarning.value = saveError.value;
    } finally {
      saving.value = false;
    }
  }

  async function saveDraft() {
    list.cancelSearch();
    if (!canEdit.value || editorDisabled.value || !editorOpen.value) return;
    const changed = collectChanges();
    if (!changed) return;
    const removed = removedIds();
    const untouched = !changed.length && !removed.length && draftName.value === baselineName.value;
    // 只多打了空格之类的，不用提交
    if (!newName.value && untouched) editor.markUnchanged();
    else await submit(changed, removed);
  }

  /** 按最新内容确认后删除；返回是否真的删了 */
  async function confirmDelete(id: string) {
    const result = await fetchProductCatalogEditor(id);
    editor.checkEditor(result, id);
    if (!result.etag) throw new Error('未取得品名编辑版本，无法删除，请重新读取。');
    const { name, products: rows } = result.data;
    const dirtyWarning = selected.value?.id === id && hasUnsavedChanges.value ? ' 当前未保存的修改也会放弃。' : '';
    const message = `删除“${name.name}”及其全部 ${rows.length} 条产品？包含所有分页。${dirtyWarning}`;
    if (!(await editor.confirmAction(message, '删除品名', '确认删除'))) return false;
    await deleteProductCatalogName(id, result.etag);
    names.value = names.value.filter(item => item.id !== id);
    countName(name.category_id, -1);
    return true;
  }

  async function deleteName(id: string) {
    list.cancelSearch();
    if (!canChange.value || navigationLocked.value) return;
    saveError.value = '';
    deleting.value = true;
    let deleted = false;
    try {
      deleted = await confirmDelete(id);
    } catch (error) {
      saveError.value = productCatalogError(error);
    } finally {
      deleting.value = false;
    }
    if (!deleted || selected.value?.id !== id) return;
    editor.resetDetail();
    if (names.value[0]) await editor.loadEditor(names.value[0]);
  }

  return { saveDraft, deleteName };
}
