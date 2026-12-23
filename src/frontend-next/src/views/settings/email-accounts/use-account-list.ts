import { ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  deleteEmailAccount,
  fetchEmailAccount,
  fetchEmailAccounts,
  setDefaultEmailAccount,
  updateEmailAccount
} from '@/api/emailAccounts';
import { apiErrorMessage } from '@/utils/api-error';
import type { EmailAccount } from '@/types/emailAccount';

interface AccountAction {
  fallback: string;
  confirm?: { message: string; title: string; button: string };
  run: () => Promise<string>;
}

export function useAccountList() {
  const accounts = ref<EmailAccount[]>([]);
  const loading = ref(false);
  const errorMessage = ref('');
  const pendingActions = ref(0);

  async function loadAccounts() {
    loading.value = true;
    errorMessage.value = '';
    try {
      accounts.value = await fetchEmailAccounts();
    } catch (error) {
      errorMessage.value = apiErrorMessage(error, { fallback: '邮件账户加载失败，请稍后重试。' });
    } finally {
      loading.value = false;
    }
  }

  /** 每次操作前重新取最新版本号，确认、提交和刷新期间都算进行中 */
  async function runAction({ fallback, confirm, run }: AccountAction) {
    pendingActions.value += 1;
    try {
      if (confirm) {
        await ElMessageBox.confirm(confirm.message, confirm.title, {
          type: 'warning',
          confirmButtonText: confirm.button,
          cancelButtonText: '取消'
        });
      }
      ElMessage.success(await run());
      await loadAccounts();
    } catch (error) {
      if (error !== 'cancel' && error !== 'close') ElMessage.error(apiErrorMessage(error, { fallback }));
    } finally {
      pendingActions.value -= 1;
    }
  }

  async function setDefault(account: EmailAccount) {
    if (account.is_default) return;
    await runAction({
      fallback: '默认邮件账户设置失败。',
      confirm: {
        message: `将“${account.display_name}”设为本账户报价邮件的默认发件邮箱？`,
        title: '设为默认',
        button: '设为默认'
      },
      run: async () => {
        const { etag } = await fetchEmailAccount(account.id);
        await setDefaultEmailAccount(account.id, etag);
        return '默认邮件账户已更新。';
      }
    });
  }

  const toggleEnabled = (account: EmailAccount) =>
    runAction({
      fallback: '邮件账户状态更新失败。',
      run: async () => {
        const { etag } = await fetchEmailAccount(account.id);
        await updateEmailAccount(account.id, { is_enabled: !account.is_enabled }, etag);
        return account.is_enabled ? '邮件账户已停用。' : '邮件账户已启用。';
      }
    });

  const removeAccount = (account: EmailAccount) =>
    runAction({
      fallback: '邮件账户删除失败。',
      confirm: {
        message: `删除“${account.display_name}”后无法恢复，是否继续？`,
        title: '删除邮件账户',
        button: '删除'
      },
      run: async () => {
        const { etag } = await fetchEmailAccount(account.id);
        await deleteEmailAccount(account.id, etag);
        return '邮件账户已删除。';
      }
    });

  return { accounts, loading, errorMessage, pendingActions, loadAccounts, setDefault, toggleEnabled, removeAccount };
}
