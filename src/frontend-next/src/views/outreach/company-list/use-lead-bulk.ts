import { reactive, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { leadBulkAction, outreachErrorMessage } from '@/api/outreach';
import type { LeadCompany } from '@/types/outreach';

type BulkAction = 'verify' | 'assign' | 'generate';

/** 勾选多家公司后的批量操作 */
export function useLeadBulk(rows: Ref<LeadCompany[]>, reloadList: () => unknown) {
  const selected = ref<LeadCompany[]>([]);
  const bulkBusy = ref(false);
  const assignForm = reactive({ visible: false, ownerId: '', error: '' });

  // 列表换了内容，之前的勾选作废，避免对看不见的公司操作
  watch(rows, () => {
    selected.value = [];
  });

  async function confirmGenerate(count: number) {
    try {
      await ElMessageBox.confirm(`给选中的 ${count} 家公司的联系人生成开发信？`, '批量生成开发信', {
        type: 'warning',
        confirmButtonText: '生成',
        cancelButtonText: '取消'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function bulk(action: BulkAction, ownerId?: string | null) {
    const ids = selected.value.map(row => row.id);
    if (!ids.length) return;
    if (action === 'generate' && !(await confirmGenerate(ids.length))) return;
    bulkBusy.value = true;
    assignForm.error = '';
    try {
      const result = await leadBulkAction(ids, action, ownerId);
      ElMessage({
        type: result.count ? 'success' : 'warning',
        message: result.message,
        duration: 6000,
        showClose: true
      });
      assignForm.visible = false;
      reloadList();
    } catch (error) {
      if (action === 'assign') assignForm.error = outreachErrorMessage(error);
      else ElMessage.error(outreachErrorMessage(error));
    } finally {
      bulkBusy.value = false;
    }
  }

  function openAssign() {
    Object.assign(assignForm, { visible: true, error: '' });
  }

  return { selected, bulkBusy, assignForm, bulk, openAssign };
}
