import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { ModelClient, ModelPage } from '@/api/ai-models';
import { outreachErrorMessage } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import type { AiConnectionTest, LlmProvider, Versioned } from '@/types/outreach';
import { settingsChanged, settingsForm, settingsPayload } from './model-display';

/** 一个模块的模型设置：接口每次都返回整块内容，统一在 apply 里换上 */
export function useModelSettings(client: ModelClient, canEdit: boolean) {
  const loading = ref(false);
  const saving = ref(false);
  /** 正在测试的 Key；测试整套设置时是 all */
  const testing = ref('');
  const errorMessage = ref('');
  const page = ref<ModelPage | null>(null);
  const etag = ref<string | null>(null);
  const testResult = ref<AiConnectionTest | null>(null);
  /** 上面这个结果测的是哪个 Key；测整套设置时是空的 */
  const testedKey = ref('');
  const form = reactive({
    provider: 'openai' as LlmProvider,
    openai_model: '',
    openai_base_url: '',
    reasoning_effort: '',
    own_connection: undefined as boolean | undefined,
    write_provider: undefined as 'openai' | 'deepseek' | undefined,
    search_provider: undefined as 'openai' | 'deepseek' | undefined,
    write_model: '',
    write_effort: '',
    deepseek_model: '',
    deepseek_effort: ''
  });

  const settings = computed(() => page.value?.settings);
  const settingsDirty = computed(() => Boolean(settings.value) && settingsChanged(form, settings.value!));
  useUnsavedChanges(() => canEdit && settingsDirty.value);

  /** 改 Key 以后也会返回整块内容，这时不能把还没保存的选择冲掉 */
  function apply(result: Versioned<ModelPage>, keepForm = false) {
    const changed = keepForm && settingsDirty.value;
    page.value = result.data;
    etag.value = result.etag;
    if (!changed) Object.assign(form, settingsForm(result.data.settings));
  }

  async function load(keepForm = false) {
    loading.value = true;
    errorMessage.value = '';
    try {
      apply(await client.fetch(), keepForm);
    } catch (error) {
      // 刷新失败时保留页面，只提示原因
      if (page.value) ElMessage.error(outreachErrorMessage(error));
      else errorMessage.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  async function save(silent = false) {
    if (!etag.value) return false;
    saving.value = true;
    try {
      apply(await client.update(settingsPayload(form), etag.value));
      if (!silent) ElMessage.success('已保存，立即生效');
      return true;
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
      return false;
    } finally {
      saving.value = false;
    }
  }

  /** 测整套设置前先保存改动。单独测一个 Key 时不保存：可能正准备换过去，先看能不能用 */
  async function runTest(keyId?: string) {
    if (!keyId && settingsDirty.value && !(await save(true))) return;
    testing.value = keyId || 'all';
    testResult.value = null;
    try {
      testResult.value = await client.test(keyId);
      testedKey.value = keyId ?? '';
      await load(true);
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      testing.value = '';
    }
  }

  return {
    canEdit,
    loading,
    saving,
    testing,
    errorMessage,
    page,
    testResult,
    testedKey,
    form,
    settings,
    settingsDirty,
    apply,
    load,
    save,
    runTest
  };
}

export type ModelSettingsState = ReturnType<typeof useModelSettings>;
