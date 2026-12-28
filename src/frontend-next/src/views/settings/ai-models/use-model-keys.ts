import { computed, reactive, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import type { ModelClient } from '@/api/ai-models';
import { outreachErrorMessage } from '@/api/outreach';
import type { AiKey, AiKeyInput } from '@/types/outreach';
import { keyProvider } from './model-display';
import type { ModelSettingsState } from './use-model-settings';

export type KeyDialogMode = 'add' | 'replace' | 'balance';

/** API Key 只写不读：填过的 Key 提交后马上从页面里清掉 */
export function useModelKeys(
  client: ModelClient,
  { page, form, apply, load }: Pick<ModelSettingsState, 'page' | 'form' | 'apply' | 'load'>,
  only?: 'deepseek'
) {
  const keyBusy = ref('');
  /** 只列正在看的那一家的；获客写信那块固定看 DeepSeek 的 */
  const provider = computed(() => only ?? keyProvider(form.provider));
  const keys = computed(() => (page.value?.keys ?? []).filter(key => key.provider === provider.value));
  const firstActiveId = computed(() => keys.value.find(key => key.is_active)?.id);
  /** DeepSeek 账号的余额：整页先出来，查到了再填。没有 = 还在查，空的 = 查不到 */
  const balances = reactive<Record<string, string>>({});
  watch(
    keys,
    rows => {
      if (!client.balance || provider.value !== 'deepseek') return;
      rows.forEach(async key => {
        balances[key.id] = await client.balance!(key.id).catch(() => '');
      });
    },
    { immediate: true }
  );

  const keyDialog = reactive({
    visible: false,
    mode: 'add' as KeyDialogMode,
    key: null as AiKey | null,
    name: '',
    apiKey: '',
    balance: undefined as number | undefined,
    saving: false,
    error: ''
  });

  /** 返回失败原因，成功返回空；失败后重新读取，下次提交用最新版本号 */
  async function saveKey(key: AiKey, payload: AiKeyInput, success: string) {
    keyBusy.value = key.id;
    try {
      apply(await client.updateKey(key.id, payload, key.version), true);
      ElMessage.success(success);
      return '';
    } catch (error) {
      await load(true);
      return outreachErrorMessage(error);
    } finally {
      keyBusy.value = '';
    }
  }

  async function changeKey(key: AiKey, payload: AiKeyInput, success = '已保存') {
    const reason = await saveKey(key, payload, success);
    if (reason) ElMessage.error(reason);
  }

  async function rename(key: AiKey) {
    let name = '';
    try {
      const answer = await ElMessageBox.prompt('给这个 Key 起个名字，方便区分（比如哪个账号、谁充的钱）', '改名', {
        inputValue: key.name,
        confirmButtonText: '保存',
        cancelButtonText: '取消',
        inputValidator: value => Boolean(value?.trim()) || '请填写名称'
      });
      name = answer.value.trim();
    } catch {
      return;
    }
    await changeKey(key, { name });
  }

  async function removeKey(key: AiKey) {
    try {
      await ElMessageBox.confirm(
        `删除「${key.name}」（${key.hint}）？删除后系统不再使用它，已有的用量记录保留。`,
        '删除 Key',
        { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
      );
    } catch {
      return;
    }
    keyBusy.value = key.id;
    try {
      apply(await client.deleteKey(key.id, key.version), true);
      ElMessage.success('已删除');
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      keyBusy.value = '';
    }
  }

  const defaultName = () => `Key ${keys.value.length + 1}`;

  function openKeyDialog(mode: KeyDialogMode, key: AiKey | null = null) {
    Object.assign(keyDialog, {
      visible: true,
      mode,
      key,
      apiKey: '',
      saving: false,
      error: '',
      name: mode === 'add' ? defaultName() : key?.name || '',
      balance: key?.balance_usd ?? undefined
    });
  }

  function closeKeyDialog() {
    keyDialog.visible = false;
    keyDialog.apiKey = '';
  }

  async function addKey(apiKey: string) {
    try {
      const name = keyDialog.name.trim() || defaultName();
      apply(await client.createKey({ name, api_key: apiKey, provider: provider.value }), true);
      ElMessage.success('已添加。可以点「测试」确认能用');
      return '';
    } catch (error) {
      return outreachErrorMessage(error);
    }
  }

  async function submitKeyDialog() {
    const { mode } = keyDialog;
    const apiKey = keyDialog.apiKey.trim();
    if (mode !== 'balance' && !apiKey) {
      ElMessage.warning('请粘贴 API Key');
      return;
    }
    // 失败后会重新读取，要用列表里最新的那条（带最新版本号）
    const key = keys.value.find(item => item.id === keyDialog.key?.id);
    keyDialog.saving = true;
    keyDialog.error = '';
    if (mode === 'add') keyDialog.error = await addKey(apiKey);
    else if (!key) keyDialog.error = '这个 Key 已被删除，请关闭窗口后重新选择。';
    else if (mode === 'replace') keyDialog.error = await saveKey(key, { api_key: apiKey }, '已换成新的 Key');
    else keyDialog.error = await saveKey(key, { balance_usd: keyDialog.balance ?? null }, '已记录余额');
    keyDialog.saving = false;
    keyDialog.apiKey = '';
    if (!keyDialog.error) keyDialog.visible = false;
  }

  return {
    balances,
    keyBusy,
    provider,
    keys,
    firstActiveId,
    keyDialog,
    changeKey,
    rename,
    removeKey,
    openKeyDialog,
    closeKeyDialog,
    submitKeyDialog
  };
}

export type ModelKeysState = ReturnType<typeof useModelKeys>;
