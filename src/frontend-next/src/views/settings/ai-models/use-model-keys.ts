import { computed, reactive, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import type { ModelClient } from '@/api/ai-models';
import { outreachErrorMessage } from '@/api/outreach';
import type { AiKey, AiKeyInput } from '@/types/outreach';
import type { ModelSettingsState } from './use-model-settings';

/** 一个模块自己的 Key，两家的都在里面 */
export function useModelKeys(client: ModelClient, { page, apply, load }: ModelSettingsState) {
  const keyBusy = ref('');
  const keys = computed(() => page.value?.keys ?? []);
  const keysOf = (provider: string) => keys.value.filter(key => key.provider === provider);
  /** DeepSeek 账号的余额：整页先出来，查到了再填。没有 = 还在查，空的 = 查不到 */
  const balances = reactive<Record<string, string>>({});
  watch(
    keys,
    rows => {
      if (!client.balance) return;
      rows
        .filter(key => key.provider === 'deepseek')
        .forEach(async key => {
          balances[key.id] = await client.balance!(key.id).catch(() => '');
        });
    },
    { immediate: true }
  );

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

  const defaultName = (provider: string) => `Key ${keysOf(provider).length + 1}`;

  /** 返回失败原因，成功返回空 */
  async function addKey(provider: string, name: string, apiKey: string) {
    try {
      const payload = { name: name.trim() || defaultName(provider), api_key: apiKey, provider };
      apply(await client.createKey(payload), true);
      ElMessage.success('已添加。可以点「测试」确认能用');
      return '';
    } catch (error) {
      return outreachErrorMessage(error);
    }
  }

  return { balances, keyBusy, keys, keysOf, defaultName, saveKey, changeKey, rename, removeKey, addKey };
}

export type ModelKeysState = ReturnType<typeof useModelKeys>;
