import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchAiSettings, outreachErrorMessage, testAiConnection, updateAiSettings } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import type { AiConnectionTest, AiSettingsPage, LlmProvider, Versioned } from '@/types/outreach';
import { settingsChanged, settingsForm, settingsPayload } from './ai-display';

/** AI 模型设置：每次保存后接口都返回整页，统一在 apply 里换上 */
export function useAiSettings() {
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('ai_gateway.view_aisettings'));
  const canEdit = computed(() => auth.hasPermission('ai_gateway.change_aisettings'));

  const loading = ref(false);
  const saving = ref(false);
  /** 正在测试的 Key；测试整套设置时是 all */
  const testing = ref('');
  const errorMessage = ref('');
  const page = ref<AiSettingsPage | null>(null);
  const etag = ref<string | null>(null);
  const testResult = ref<AiConnectionTest | null>(null);
  const form = reactive({
    provider: 'openai' as LlmProvider,
    openai_model: '',
    openai_base_url: '',
    reasoning_effort: '',
    classify_replies: false,
    grading_rules: ''
  });

  const settings = computed(() => page.value?.settings);
  const settingsDirty = computed(() => Boolean(settings.value) && settingsChanged(form, settings.value!));
  useUnsavedChanges(() => canEdit.value && settingsDirty.value);

  function apply(result: Versioned<AiSettingsPage>) {
    page.value = result.data;
    etag.value = result.etag;
    Object.assign(form, settingsForm(result.data.settings));
  }

  async function load() {
    loading.value = true;
    errorMessage.value = '';
    try {
      apply(await fetchAiSettings());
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
      const payload = settingsPayload(form, settings.value?.default_grading_rules ?? '');
      apply(await updateAiSettings(payload, etag.value));
      if (!silent) ElMessage.success('已保存，立即生效');
      return true;
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
      return false;
    } finally {
      saving.value = false;
    }
  }

  /** 测试用的是保存过的设置，有改动先保存 */
  async function runTest(keyId?: string) {
    if (settingsDirty.value && !(await save(true))) return;
    testing.value = keyId || 'all';
    testResult.value = null;
    try {
      testResult.value = await testAiConnection(keyId);
      await load();
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      testing.value = '';
    }
  }

  return {
    canView,
    canEdit,
    loading,
    saving,
    testing,
    errorMessage,
    page,
    testResult,
    form,
    settings,
    settingsDirty,
    apply,
    load,
    save,
    runTest
  };
}

export type AiSettingsState = ReturnType<typeof useAiSettings>;
