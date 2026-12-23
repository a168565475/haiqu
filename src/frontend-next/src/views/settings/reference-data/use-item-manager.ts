import { reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import * as api from '@/api/referenceData';
import { apiErrorMessage } from '@/utils/api-error';
import type { DictionaryItem, DictionaryItemInput, DictionaryType } from '@/types/referenceData';
import { useAuthStore } from '@/stores/auth';
import { askReason, confirmed } from '../shared/ask-reason';
import { permissions } from './reference-text';
import type { ReferenceData } from './use-reference-data';
import { errorStatus, writeErrorText } from './write-error';

const emptyItem = (typeId: string): DictionaryItemInput & { id: string } => ({
  id: '',
  dictionary_type: typeId,
  item_code: '',
  display_name: '',
  english_name: '',
  description: '',
  sort_order: 0,
  color: '',
  extra_data: {}
});

/** 某个字典类型下的字典项：增改、停用启用、归档 */
export function useItemManager(data: ReferenceData) {
  const auth = useAuthStore();
  const itemManagerVisible = ref(false);
  const itemLoading = ref(false);
  const managedType = ref<DictionaryType | null>(null);
  const itemRows = ref<DictionaryItem[]>([]);
  const itemDialogVisible = ref(false);
  const itemSaving = ref(false);
  const itemActionPending = ref(false);
  const itemEditing = ref(false);
  const itemError = ref('');
  const itemForm = reactive(emptyItem(''));
  let itemEtag = '';

  async function loadManagedItems() {
    if (!managedType.value) return;
    itemLoading.value = true;
    try {
      const query = { type_code: managedType.value.code, page_size: 100 };
      itemRows.value = (await api.fetchDictionaryItems(query)).data;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '字典项加载失败' }));
    } finally {
      itemLoading.value = false;
    }
  }

  const reload = () => Promise.all([data.loadPage(), loadManagedItems()]);

  async function openItemManager(row: DictionaryType) {
    managedType.value = row;
    itemRows.value = [];
    itemManagerVisible.value = true;
    await loadManagedItems();
  }

  function openCreateItem(type?: DictionaryType | null) {
    Object.assign(itemForm, emptyItem(type?.id ?? ''));
    itemEtag = '';
    itemEditing.value = false;
    itemError.value = '';
    itemDialogVisible.value = true;
  }

  async function openItemEditor(row: DictionaryItem) {
    try {
      const response = await api.fetchDictionaryItem(row.id);
      Object.assign(itemForm, response.data);
      itemEtag = response.etag;
      itemEditing.value = true;
      itemError.value = '';
      itemDialogVisible.value = true;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '字典项加载失败' }));
    }
  }

  async function saveItem() {
    itemSaving.value = true;
    itemError.value = '';
    const payload: DictionaryItemInput = {
      dictionary_type: itemForm.dictionary_type,
      item_code: itemForm.item_code.trim().toUpperCase(),
      display_name: itemForm.display_name.trim(),
      english_name: itemForm.english_name.trim(),
      description: itemForm.description.trim(),
      sort_order: itemForm.sort_order,
      color: itemForm.color.trim(),
      extra_data: itemForm.extra_data
    };
    try {
      if (itemEditing.value) await api.updateDictionaryItem(itemForm.id, payload, itemEtag);
      else await api.createDictionaryItem(payload);
      itemDialogVisible.value = false;
      ElMessage.success(`字典项已${itemEditing.value ? '保存' : '新增'}，发布后业务页面生效`);
      await reload();
    } catch (error) {
      itemError.value = await writeErrorText(error, '字典项保存失败', reload);
    } finally {
      itemSaving.value = false;
    }
  }

  /** 启用模块授权后，停用、启用、归档各有单独的权限 */
  function canItemAction(action: 'activate' | 'deactivate' | 'archive') {
    return auth.user?.module_access_enabled
      ? data.can(`access_control.${action}_reference_referencedictionary`)
      : data.can(permissions.changeItem);
  }

  /** 停用、启用、归档共用：同一时间只做一个，失败时说明原因 */
  async function runItemAction(label: string, action: () => Promise<boolean>) {
    if (itemActionPending.value) return;
    itemActionPending.value = true;
    try {
      if (await action()) {
        ElMessage.success(`字典项已${label}`);
        await reload();
      }
    } catch (error) {
      const text = await writeErrorText(error, `${label}失败`, reload);
      if (text) ElMessage.error(text);
    } finally {
      itemActionPending.value = false;
    }
  }

  /** 仍被引用时后端返回 409，要用户再确认一次才停用 */
  async function deactivateReferenced(row: DictionaryItem, reason: string) {
    const agreed = await confirmed(
      ElMessageBox.confirm(
        `该字典项仍被 ${row.reference_count} 条业务数据引用。停用后历史数据继续显示，但新建业务不可再选。`,
        '停用引用确认',
        { type: 'warning', confirmButtonText: '确认停用', cancelButtonText: '取消' }
      )
    );
    if (!agreed) return false;
    const fresh = await api.fetchDictionaryItem(row.id);
    await api.changeDictionaryItemStatus(row.id, 'deactivate', fresh.etag, reason, true);
    return true;
  }

  async function submitItemStatus(row: DictionaryItem) {
    const action = row.status === 'ACTIVE' ? 'deactivate' : 'activate';
    const label = action === 'deactivate' ? '停用' : '启用';
    const reason = await askReason({
      message: `请输入${label}原因，变更将在发布后生效。`,
      title: `${label}字典项`,
      confirmText: label
    });
    if (!reason) return false;
    const detail = await api.fetchDictionaryItem(row.id);
    try {
      await api.changeDictionaryItemStatus(row.id, action, detail.etag, reason);
      return true;
    } catch (error) {
      if (action === 'deactivate' && errorStatus(error) === 409) return deactivateReferenced(row, reason);
      throw error;
    }
  }

  const changeItemStatus = (row: DictionaryItem) =>
    runItemAction(row.status === 'ACTIVE' ? '停用' : '启用', () => submitItemStatus(row));

  async function archiveItem(row: DictionaryItem) {
    if (row.reference_count > 0) {
      await ElMessageBox.alert(
        `该字典项仍被 ${row.reference_count} 条业务数据引用，只能停用，不能归档。`,
        '引用中不可删除',
        { type: 'warning', confirmButtonText: '我知道了' }
      );
      return;
    }
    await runItemAction('归档', async () => {
      const reason = await askReason({
        message: '归档后该字典项不再出现在管理列表，请填写原因。',
        title: '归档字典项',
        confirmText: '确认归档',
        warning: true
      });
      if (!reason) return false;
      const detail = await api.fetchDictionaryItem(row.id);
      await api.archiveDictionaryItem(row.id, detail.etag, reason);
      return true;
    });
  }

  return {
    itemManagerVisible,
    itemLoading,
    managedType,
    itemRows,
    itemDialogVisible,
    itemSaving,
    itemActionPending,
    itemEditing,
    itemError,
    itemForm,
    openItemManager,
    openCreateItem,
    openItemEditor,
    saveItem,
    canItemAction,
    changeItemStatus,
    archiveItem
  };
}

export type ItemManager = ReturnType<typeof useItemManager>;
