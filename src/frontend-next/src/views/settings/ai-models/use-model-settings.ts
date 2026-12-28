import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { ModelClient, ModelPage } from '@/api/ai-models';
import { outreachErrorMessage } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import type { LlmProvider, Versioned } from '@/types/outreach';
import { settingsChanged, settingsForm, settingsPayload } from './model-display';

/** 一个模块的模型设置：接口每次都返回整块内容，统一在 apply 里换上 */
export function useModelSettings(client: ModelClient, canEdit: boolean) {
  const loading = ref(false);
  const errorMessage = ref('');
  const page = ref<ModelPage | null>(null);
  const etag = ref<string | null>(null);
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

  /** 返回没存成的原因，存成了或没有改动是空的 */
  async function save() {
    if (!etag.value || !settingsDirty.value) return '';
    try {
      apply(await client.update(settingsPayload(form), etag.value));
      return '';
    } catch (error) {
      return outreachErrorMessage(error);
    }
  }

  return {
    canEdit,
    loading,
    errorMessage,
    page,
    form,
    settings,
    settingsDirty,
    apply,
    load,
    save
  };
}

export type ModelSettingsState = ReturnType<typeof useModelSettings>;
