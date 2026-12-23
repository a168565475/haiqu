import { ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchFinanceStatement, voidFinanceStatement } from '@/api/financeStatements';
import type { FinanceStatement } from '@/types/financeStatements';
import { requestMessage } from '../shared/request-error';

/** 作废对账单：先读最新单据，再填原因提交 */
export function useStatementVoid(allowed: () => boolean, reloadList: () => Promise<unknown>) {
  const voidOpen = ref(false);
  const voidRecord = ref<FinanceStatement>();
  const voidReason = ref('');
  const voidError = ref('');
  const voidBusy = ref(false);

  async function startVoid(row: FinanceStatement) {
    if (!allowed()) return;
    voidReason.value = '';
    voidError.value = '';
    voidRecord.value = undefined;
    voidOpen.value = true;
    voidBusy.value = true;
    try {
      voidRecord.value = await fetchFinanceStatement(row.id);
    } catch (error) {
      voidError.value = requestMessage(error);
    } finally {
      voidBusy.value = false;
    }
  }

  async function closeVoid() {
    if (voidBusy.value) {
      ElMessage.warning('提交结果尚未确认，请先完成当前请求。');
      return;
    }
    if (voidReason.value.trim()) {
      try {
        await ElMessageBox.confirm('有未保存的内容，确定放弃？', '离开未保存表单', {
          confirmButtonText: '放弃修改',
          cancelButtonText: '继续填写'
        });
      } catch {
        return;
      }
    }
    voidOpen.value = false;
    voidReason.value = '';
  }

  async function submitVoid() {
    const current = voidRecord.value;
    if (voidBusy.value || !current || !allowed()) return;
    const reason = voidReason.value.trim();
    if (!reason) {
      voidError.value = '请填写作废原因。';
      return;
    }
    voidBusy.value = true;
    voidError.value = '';
    try {
      await voidFinanceStatement(current.id, reason, current.etag);
      voidOpen.value = false;
      voidReason.value = '';
      ElMessage.success('对账单已作废，历史保留');
      await reloadList();
    } catch (error) {
      voidError.value = requestMessage(error);
    } finally {
      voidBusy.value = false;
    }
  }

  return { voidOpen, voidRecord, voidReason, voidError, voidBusy, startVoid, closeVoid, submitVoid };
}

export type StatementVoid = ReturnType<typeof useStatementVoid>;
