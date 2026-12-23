import { computed, onBeforeUnmount, reactive, ref } from 'vue';
import { isAxiosError } from 'axios';
import * as api from '@/api/wecom';
import type { WeComConfig, WeComConfigResponse, WeComConfigWrite } from '@/types/wecom';
import { useAuthStore } from '@/stores/auth';
import { credentialKeys, credentialLabels } from './config-text';
import type { CredentialKey } from './config-text';

/** 接口会把密钥原文一起返回；只留下“有没有、能不能读”，原文不进页面状态 */
function withoutCredentials(data: WeComConfig): WeComConfig {
  const hidden = credentialKeys.map(key => [key, data[key] === null ? null : '']);
  return { ...data, ...Object.fromEntries(hidden) };
}

/** 接入配置：密钥只能填新的，不显示已保存的；留空就是保留原值 */
export function useWeComConfig() {
  const auth = useAuthStore();
  const permitted = computed(() => auth.managementCan('access_control.manage_wecom'));
  const config = ref<WeComConfig>();
  const etag = ref('');
  const loading = ref(false);
  const saving = ref(false);
  const checking = ref(false);
  const stale = ref(false);
  const loadError = ref('');
  const operationError = ref('');
  const notice = ref('');
  const form = reactive({ enabled: false, secret: '', callback_token: '', callback_aes_key: '' });
  let disposed = false;

  const busy = computed(() => loading.value || saving.value || checking.value);
  const credentialReadErrors = computed(() =>
    credentialKeys.filter(key => config.value?.[key] === null || config.value?.credential_read_errors.includes(key))
  );
  const credentialReadMessage = computed(() =>
    credentialReadErrors.value.map(key => `${credentialLabels[key]}读取失败`).join('；')
  );
  const typedCredentials = computed(() => credentialKeys.filter(key => form[key].trim()));
  const dirty = computed(
    () => Boolean(config.value) && (form.enabled !== config.value?.enabled || typedCredentials.value.length > 0)
  );
  const canSave = computed(
    () => Boolean(config.value) && Boolean(etag.value) && !busy.value && !stale.value && !loadError.value
  );
  const canCheck = computed(
    () =>
      canSave.value &&
      !dirty.value &&
      Boolean(config.value?.has_secret && config.value.encryption_ready) &&
      config.value?.secret !== null
  );
  const switchDisabled = computed(() => {
    if (busy.value || stale.value) return true;
    const ready = config.value?.configuration_complete && config.value.last_check_status === 'SUCCESS';
    return !form.enabled && !ready;
  });

  function credentialStatus(key: CredentialKey) {
    if (credentialReadErrors.value.includes(key)) return '读取失败';
    return config.value?.[`has_${key}`] ? '已配置' : '未配置';
  }

  function clearCredentials() {
    credentialKeys.forEach(key => {
      form[key] = '';
    });
  }

  function applyConfig(result: WeComConfigResponse) {
    config.value = withoutCredentials(result.data);
    etag.value = result.etag;
    form.enabled = result.data.enabled;
    clearCredentials();
    stale.value = false;
  }

  function handleFailure(error: unknown) {
    if (disposed) return;
    stale.value = isAxiosError(error) && error.response?.status === 412;
    operationError.value = api.wecomError(error);
  }

  async function loadConfig() {
    if (!permitted.value || busy.value) return;
    loading.value = true;
    loadError.value = '';
    operationError.value = '';
    notice.value = '';
    try {
      const result = await api.getWeComConfig();
      if (!disposed) applyConfig(result);
    } catch (error) {
      if (!disposed) loadError.value = `无法读取企业微信配置。${api.wecomError(error)}`;
    } finally {
      loading.value = false;
    }
  }

  function invalidCredential() {
    const aesKey = form.callback_aes_key.trim();
    const token = form.callback_token.trim();
    if (aesKey && aesKey.length !== 43) return 'EncodingAESKey 应为 43 位，请按企业微信后台生成值填写。';
    if (token && !/^[A-Za-z0-9]{1,32}$/.test(token)) return '消息回调 Token 应为不超过 32 位的字母或数字。';
    return '';
  }

  async function saveConfig() {
    if (!permitted.value || !canSave.value || !config.value) return;
    notice.value = '';
    operationError.value = invalidCredential();
    if (operationError.value) return;
    const { corp_id: corpId, agent_id: agentId, erp_origin: origin } = config.value;
    const payload: WeComConfigWrite = {
      corp_id: corpId,
      agent_id: String(agentId),
      erp_origin: origin,
      enabled: form.enabled,
      ...Object.fromEntries(typedCredentials.value.map(key => [key, form[key].trim()]))
    };
    saving.value = true;
    try {
      const result = await api.saveWeComConfig(payload, etag.value);
      if (disposed) return;
      applyConfig(result);
      notice.value = credentialReadErrors.value.length
        ? '配置已保存；仍有凭据读取失败，请重新填写对应字段。'
        : '配置已保存。';
    } catch (error) {
      handleFailure(error);
    } finally {
      saving.value = false;
    }
  }

  async function checkConnection() {
    if (!canCheck.value) return;
    checking.value = true;
    operationError.value = '';
    notice.value = '';
    try {
      const result = await api.checkWeComConnection(etag.value);
      if (disposed) return;
      applyConfig(result);
      notice.value =
        result.data.last_check_status === 'SUCCESS'
          ? '服务器连接检查通过；仍需从企业微信工作台验证实际登录。'
          : '服务器连接检查未通过，请核对配置。';
    } catch (error) {
      handleFailure(error);
    } finally {
      checking.value = false;
    }
  }

  async function copyAddress(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      notice.value = '已复制。';
    } catch {
      operationError.value = '浏览器未允许复制，请选中地址手动复制。';
    }
  }

  onBeforeUnmount(() => {
    disposed = true;
    clearCredentials();
    config.value = undefined;
    etag.value = '';
  });

  return {
    permitted,
    config,
    form,
    loading,
    saving,
    checking,
    stale,
    busy,
    loadError,
    operationError,
    notice,
    dirty,
    canSave,
    canCheck,
    switchDisabled,
    credentialReadMessage,
    credentialStatus,
    loadConfig,
    saveConfig,
    checkConnection,
    copyAddress
  };
}

export type WeComConfigState = ReturnType<typeof useWeComConfig>;
