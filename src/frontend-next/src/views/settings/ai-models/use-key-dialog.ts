import { reactive } from 'vue';
import { ElMessage } from 'element-plus';
import type { AiModule } from '@/api/ai-models';
import type { AiKey } from '@/types/outreach';
import type { ModelModule } from './use-ai-models';

export type KeyDialogMode = 'add' | 'replace' | 'balance';

/** 添加、换 Key、记录余额共用一个窗口。API Key 只写不读：填过的提交后马上从页面里清掉 */
export function useKeyDialog(modules: () => ModelModule[]) {
  const dialog = reactive({
    visible: false,
    mode: 'add' as KeyDialogMode,
    module: 'outreach' as AiModule,
    provider: 'deepseek',
    key: null as AiKey | null,
    name: '',
    apiKey: '',
    balance: undefined as number | undefined,
    saving: false,
    error: ''
  });
  const current = () => modules().find(item => item.key === dialog.module)!;

  function open(mode: KeyDialogMode, module: ModelModule, key: AiKey | null = null) {
    const provider = key?.provider ?? 'deepseek';
    Object.assign(dialog, {
      visible: true,
      mode,
      module: module.key,
      provider,
      key,
      name: '',
      apiKey: '',
      balance: key?.balance_usd ?? undefined,
      saving: false,
      error: ''
    });
  }

  function close() {
    dialog.visible = false;
    dialog.apiKey = '';
  }

  async function run(apiKey: string) {
    const { keys, addKey, saveKey } = current().keys;
    if (dialog.mode === 'add') return addKey(dialog.provider, dialog.name, apiKey);
    // 失败后会重新读取，要用列表里最新的那条（带最新版本号）
    const key = keys.value.find(item => item.id === dialog.key?.id);
    if (!key) return '这个 Key 已被删除，请关闭窗口后重新选择。';
    if (dialog.mode === 'replace') return saveKey(key, { api_key: apiKey }, '已换成新的 Key');
    return saveKey(key, { balance_usd: dialog.balance ?? null }, '已记录余额');
  }

  async function submit() {
    const apiKey = dialog.apiKey.trim();
    if (dialog.mode !== 'balance' && !apiKey) {
      ElMessage.warning('请粘贴 API Key');
      return;
    }
    dialog.saving = true;
    dialog.error = await run(apiKey);
    dialog.saving = false;
    dialog.apiKey = '';
    if (!dialog.error) dialog.visible = false;
  }

  return { dialog, current, open, close, submit };
}

export type KeyDialogState = ReturnType<typeof useKeyDialog>;
