import { computed } from 'vue';
import {
  createMaterialCatalog,
  deleteMaterialCatalog,
  fetchMaterialCatalog,
  materialCatalogError,
  materialCatalogErrorStatus,
  saveMaterialCatalog
} from '@/api/materialCatalog';
import { createClientUuid } from '@/utils/clientUuid';
import { fixedCategoryUnits } from '@/components/products/materialSelection';
import { draftPayload } from './draft';
import type { CatalogDetail } from './use-catalog-detail';
import type { CatalogList } from './use-catalog-list';

/** 新增、整档保存和删除品名 */
export function useCatalogSave(detail: CatalogDetail, list: CatalogList) {
  const { catalog, definitions, template, etag, selectedId, addingName } = detail;
  const { saving, collecting, deleting, saveError, versionWarning, editingDisabled, navigationLocked } = detail;

  const categoryDefinition = computed(() =>
    definitions.value?.categories.find(item => item.key === list.category.value)
  );
  const templateOptions = computed(
    () => categoryDefinition.value?.templates.map(item => ({ value: item.key, label: item.label })) ?? []
  );

  function showSaveError(issue: unknown) {
    saveError.value = materialCatalogError(issue);
    if ([412, 428].includes(materialCatalogErrorStatus(issue) ?? 0)) versionWarning.value = saveError.value;
  }

  /** 新建面料先带上“米”，新建管材先带上“根”，BOM 里只认这两个单位 */
  function initialUnits() {
    const unit = fixedCategoryUnits[list.category.value];
    return unit ? [{ id: createClientUuid(), scope: 'BASE' as const, unit_id: '', unit_name: unit }] : [];
  }

  async function startName() {
    const definition = categoryDefinition.value;
    if (!detail.canAdd.value || list.listLoading.value || list.optionsLoading.value || !definition) return;
    list.cancelPendingSearch();
    if (!(await detail.canLeave())) return;
    detail.resetDetail();
    addingName.value = true;
    catalog.value = {
      id: createClientUuid(),
      category_key: list.category.value,
      template_key: definition.templates[0]?.key || '',
      name: '',
      spray_enabled: false,
      base_warehouse_id: null,
      base_zone_id: null,
      semi_warehouse_id: null,
      values: [],
      units: initialUnits(),
      updated_at: ''
    };
  }

  async function changeTemplate(nextTemplate: string) {
    const item = catalog.value;
    if (!item || !addingName.value || !detail.canAdd.value || navigationLocked.value) return;
    if (item.template_key === nextTemplate) return;
    const filled = item.values.length || item.units.length || detail.hasPendingEditors.value;
    if (filled && !(await detail.confirmAction('切换模板会清除当前草稿的属性和单位，是否继续？', '切换模板', '切换')))
      return;
    Object.assign(item, { template_key: nextTemplate, values: [], units: initialUnits(), spray_enabled: false });
    detail.editorGeneration.value += 1;
  }

  /** 每个属性里还没确认的输入都收进草稿；某一行出错不影响其他行 */
  async function collectInputs() {
    const results = await Promise.all(
      [...detail.editors.value].map(async ([key, editor]) => ({ key, valid: await editor.flushDraft() }))
    );
    const failed = results.filter(item => !item.valid);
    if (!failed.length) return '';
    const hiddenSpray = !catalog.value?.spray_enabled && failed.some(item => item.key.startsWith('SPRAY:'));
    return hiddenSpray
      ? '喷塑属性仍有未完成输入，请开启喷塑检查或取消该输入。草稿已保留。'
      : '请检查属性输入，草稿已保留。';
  }

  async function validateDraft() {
    const inputError = await collectInputs();
    if (inputError) return inputError;
    if (!catalog.value?.name.trim()) return '请输入品名。';
    return template.value ? '' : '请选择有效的品名模板。';
  }

  async function submitDraft() {
    const item = catalog.value!;
    const payload = { ...draftPayload(item), name: item.name.trim() };
    const sequence = detail.detailVersion();
    const creating = addingName.value;
    saving.value = true;
    const result = creating
      ? await createMaterialCatalog({
          ...payload,
          category_key: item.category_key,
          template_key: item.template_key
        })
      : await saveMaterialCatalog(selectedId.value, payload, etag.value);
    if (sequence !== detail.detailVersion()) return;
    detail.applyDetail(result);
    if (creating) {
      list.search.value = '';
      list.page.value = 1;
    }
    await list.loadList(true);
    // 新品名可能不在第一页，也要能在左侧看到
    if (list.names.value.some(row => row.id === result.data.id)) list.syncName(result.data);
    else list.names.value.unshift(result.data);
  }

  async function saveDraft() {
    if (!catalog.value || !detail.canEdit.value || editingDisabled.value) return;
    list.cancelPendingSearch();
    saveError.value = '';
    collecting.value = true;
    try {
      saveError.value = await validateDraft();
      if (!saveError.value) await submitDraft();
    } catch (issue) {
      showSaveError(issue);
    } finally {
      saving.value = false;
      collecting.value = false;
    }
  }

  async function deleteName(id: string) {
    const item = list.names.value.find(row => row.id === id);
    if (!item || !detail.canChange.value || navigationLocked.value || list.listLoading.value) return;
    list.cancelPendingSearch();
    const isSelected = selectedId.value === id;
    if (isSelected && !(await detail.canLeave())) return;
    const message = `确定永久删除品名“${item.name}”及其选项吗？已被业务单据使用的品名无法删除。`;
    if (!(await detail.confirmAction(message, '删除品名', '删除'))) return;
    deleting.value = true;
    try {
      const version = isSelected ? etag.value : (await fetchMaterialCatalog(id)).etag;
      if (!version) throw new Error('未取得档案版本，请重新读取后再删除。');
      await deleteMaterialCatalog(id, version);
      if (list.names.value.length === 1 && list.page.value > 1) list.page.value -= 1;
      await list.loadList(!isSelected);
    } catch (issue) {
      if (isSelected) showSaveError(issue);
      else list.listError.value = materialCatalogError(issue);
    } finally {
      deleting.value = false;
    }
  }

  return { templateOptions, startName, changeTemplate, saveDraft, deleteName };
}
