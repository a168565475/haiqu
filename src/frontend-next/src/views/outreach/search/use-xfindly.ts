import { ElMessage, ElMessageBox } from 'element-plus';
import {
  connectXfindly,
  outreachErrorMessage,
  refreshXfindlyAccount,
  removeXfindlyAccount,
  updateXfindlyAccount,
  updateXfindlyAutoLimit
} from '@/api/outreach';
import type { XfindlyAccount, XfindlyAutoLimit } from '@/types/outreach';
import type { SearchPageState } from './use-search-page';

/** XFindly 账号：连接时整页跳去对方网站授权，再带着结果跳回来 */
export function useXfindly({ busy, dirty, apply, load, run }: SearchPageState) {
  async function startXfindlyConnect() {
    busy.value = 'xfindly-connect';
    try {
      const { url } = await connectXfindly();
      window.location.href = url;
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
      busy.value = '';
    }
  }

  async function changeXfindlyOwner(account: XfindlyAccount, ownerId: string | null) {
    const result = await run(account.id, () => updateXfindlyAccount(account.id, ownerId || null));
    if (result) apply(result, dirty.value);
  }

  async function changeAutoLimit(row: XfindlyAutoLimit, value: number | null | undefined) {
    const limit = Math.max(0, Math.floor(value ?? 0));
    if (limit === row.daily_limit) return;
    const result = await run(`auto-${row.employee_id}`, () => updateXfindlyAutoLimit(row.employee_id, limit));
    if (result) apply(result, dirty.value);
  }

  async function refreshXfindly(account: XfindlyAccount) {
    const result = await run(`refresh-${account.id}`, () => refreshXfindlyAccount(account.id), { success: '' });
    if (result) apply(result, dirty.value);
    else await load(true);
  }

  async function removeXfindly(account: XfindlyAccount) {
    try {
      await ElMessageBox.confirm(`断开 XFindly 账号「${account.label}」？`, '断开账号', {
        type: 'warning',
        confirmButtonText: '断开',
        cancelButtonText: '取消'
      });
    } catch {
      return;
    }
    const result = await run(account.id, () => removeXfindlyAccount(account.id), { success: '已断开' });
    if (result) apply(result, dirty.value);
  }

  return { startXfindlyConnect, changeXfindlyOwner, changeAutoLimit, refreshXfindly, removeXfindly };
}
