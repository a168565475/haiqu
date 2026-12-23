import { reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import * as api from '@/api/referenceData';
import { apiErrorMessage } from '@/utils/api-error';
import type { DictionaryType } from '@/types/referenceData';
import { permissions } from './reference-text';
import type { ReferenceData } from './use-reference-data';
import { writeErrorText } from './write-error';

interface SortRow {
  id: string;
  name: string;
  original: number;
  sortOrder: number;
}

async function saveTypeOrder(row: SortRow) {
  const detail = await api.fetchDictionaryType(row.id);
  const { chinese_name, english_name, group_code, description } = detail.data;
  const payload = { chinese_name, english_name, group_code, sort_order: row.sortOrder, description };
  await api.updateDictionaryType(row.id, payload, detail.etag);
}

/** 字典类型的编辑和批量排序；都只存草稿，发布后才生效 */
export function useTypeEditor(data: ReferenceData) {
  const typeDialogVisible = ref(false);
  const typeSaving = ref(false);
  const typeError = ref('');
  const typeForm = reactive({
    id: '',
    code: '',
    chinese_name: '',
    english_name: '',
    group_code: '',
    sort_order: 0,
    description: ''
  });
  let typeEtag = '';

  async function openTypeEditor(row: DictionaryType) {
    if (!data.can(permissions.changeType)) return;
    try {
      const response = await api.fetchDictionaryType(row.id);
      Object.assign(typeForm, response.data);
      typeEtag = response.etag;
      typeError.value = '';
      typeDialogVisible.value = true;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '字典类型加载失败' }));
    }
  }

  async function saveType() {
    typeSaving.value = true;
    typeError.value = '';
    try {
      const payload = {
        chinese_name: typeForm.chinese_name.trim(),
        english_name: typeForm.english_name.trim(),
        group_code: typeForm.group_code.trim().toUpperCase(),
        sort_order: typeForm.sort_order,
        description: typeForm.description.trim()
      };
      await api.updateDictionaryType(typeForm.id, payload, typeEtag);
      typeDialogVisible.value = false;
      ElMessage.success('字典类型已保存为待发布变更');
      await data.loadPage();
    } catch (error) {
      typeError.value = await writeErrorText(error, '字典类型保存失败', data.loadPage);
    } finally {
      typeSaving.value = false;
    }
  }

  const sortDialogVisible = ref(false);
  const sortSaving = ref(false);
  const sortError = ref('');
  const sortRows = ref<SortRow[]>([]);

  function openSortDialog() {
    sortRows.value = data.visibleDictionaryTypes.value.map(item => ({
      id: item.id,
      name: item.chinese_name,
      original: item.sort_order,
      sortOrder: item.sort_order
    }));
    sortError.value = '';
    sortDialogVisible.value = true;
  }

  async function saveSortOrder() {
    const changed = sortRows.value.filter(row => row.sortOrder !== row.original);
    if (!changed.length) {
      sortDialogVisible.value = false;
      return;
    }
    sortSaving.value = true;
    sortError.value = '';
    try {
      // 一条存完再存下一条，中途失败时不会继续往后改
      await changed.reduce((previous, row) => previous.then(() => saveTypeOrder(row)), Promise.resolve());
      sortDialogVisible.value = false;
      ElMessage.success('排序已保存为待发布变更');
      await data.loadPage();
    } catch (error) {
      sortError.value = await writeErrorText(error, '批量排序保存失败', data.loadPage);
    } finally {
      sortSaving.value = false;
    }
  }

  return {
    typeDialogVisible,
    typeSaving,
    typeError,
    typeForm,
    openTypeEditor,
    saveType,
    sortDialogVisible,
    sortSaving,
    sortError,
    sortRows,
    openSortDialog,
    saveSortOrder
  };
}

export type TypeEditor = ReturnType<typeof useTypeEditor>;
