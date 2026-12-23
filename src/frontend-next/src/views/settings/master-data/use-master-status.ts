import { ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import * as api from '@/api/referenceData';
import { apiErrorMessage } from '@/utils/api-error';
import type { MasterDataRecord, MasterDataResource } from '@/types/referenceData';
import { askReason } from '../shared/ask-reason';
import type { MasterList } from './use-master-list';

type CodedResource = Exclude<MasterDataResource, 'exchange-rates'>;

/** 停用、启用和归档；都要写原因，被业务引用时由后端拒绝 */
export function useMasterStatus(list: MasterList) {
  const pendingActions = ref(0);

  async function run(label: string, referenced: string, action: () => Promise<string | undefined>) {
    if (!list.canChangeSelected.value || list.isExchangeRate.value) return;
    pendingActions.value += 1;
    try {
      const message = await action();
      if (!message) return;
      ElMessage.success(message);
      await list.reload();
    } catch (error) {
      const status = isAxiosError(error) ? error.response?.status : undefined;
      if (status === 412) {
        ElMessage.warning('记录已被其他用户修改，请刷新后重试');
        await list.loadRecords();
      } else if (status === 409) {
        const text = apiErrorMessage(error, { fallback: referenced });
        await ElMessageBox.alert(text, '引用中的资料', { type: 'warning' });
      } else {
        ElMessage.error(apiErrorMessage(error, { fallback: `${label}失败` }));
      }
    } finally {
      pendingActions.value -= 1;
    }
  }

  const changeStatus = (row: MasterDataRecord) => {
    const deactivating = row.status === 'ACTIVE';
    const label = deactivating ? '停用' : '启用';
    return run(label, '该资料仍被业务引用，当前操作已阻止。', async () => {
      const resource = list.selectedCategory.value.resource as CodedResource;
      const detail = await api.fetchMasterDataRecord(resource, row.id);
      const reason = await askReason({
        message: deactivating ? '停用后历史数据继续显示，但新建业务不可再选择。请输入原因。' : '请输入重新启用原因。',
        title: `${label}${list.selectedCategory.value.label}`,
        confirmText: label
      });
      if (!reason) return undefined;
      await api.changeMasterDataStatus(resource, row.id, deactivating ? 'deactivate' : 'activate', detail.etag, reason);
      return `${label}成功`;
    });
  };

  const archiveRecord = (row: MasterDataRecord) =>
    run('归档', '该资料仍被业务引用，不能归档。', async () => {
      const resource = list.selectedCategory.value.resource as CodedResource;
      const detail = await api.fetchMasterDataRecord(resource, row.id);
      const reason = await askReason({
        message: '归档后默认列表不再显示该资料，请输入归档原因。',
        title: '归档资料',
        confirmText: '确认归档',
        warning: true
      });
      if (!reason) return undefined;
      await api.archiveMasterDataRecord(resource, row.id, detail.etag, reason);
      return '资料已归档';
    });

  return { pendingActions, changeStatus, archiveRecord };
}
