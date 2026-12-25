import type { ModelInput, ModelPage } from '@/api/ai-models';
import type { LlmProvider } from '@/types/outreach';

export const DEFAULT_BASE_URL = 'https://api.openai.com/v1';

const reasoningLabels: Record<string, string> = {
  '': '默认',
  low: '低',
  medium: '中',
  high: '高',
  xhigh: '很高',
  max: '最高'
};
export const reasoningLabel = (value: string) => reasoningLabels[value] || value;

const keyErrors: Record<string, string> = {
  QUOTA_EXCEEDED: '额度用完',
  AUTH_FAILED: 'Key 无效或被停用',
  KEY_DECRYPT_FAILED: '无法解密，请重填',
  MODEL_NOT_FOUND: '型号不可用',
  CONNECTION_FAILED: '连不上 OpenAI'
};
export const keyErrorLabel = (code: string) => keyErrors[code] || code;

/** 余额低于这个数时标红 */
export const LOW_BALANCE = 5;

export function money(value: number | null | undefined, digits = 2) {
  return value === null || value === undefined ? '—' : `$${Number(value).toFixed(digits)}`;
}

export function tokens(value: number) {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  return value >= 10_000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

type ModelSettings = ModelPage['settings'];

/** 表单里的写法：接口地址是默认值时留空 */
export function settingsForm(settings: ModelSettings) {
  return {
    provider: (settings.provider === 'fake' ? 'fake' : 'openai') as LlmProvider,
    openai_model: settings.openai_model,
    openai_base_url: settings.openai_base_url === DEFAULT_BASE_URL ? '' : settings.openai_base_url,
    reasoning_effort: settings.reasoning_effort,
    own_connection: settings.own_connection
  };
}

export type ModelSettingsForm = ReturnType<typeof settingsForm>;

/** 有 own_connection 的是企业智能体：供应商不能选，不提交 */
export function settingsPayload(form: ModelSettingsForm): ModelInput {
  const shared = {
    openai_model: form.openai_model.trim(),
    openai_base_url: form.openai_base_url.trim(),
    reasoning_effort: form.reasoning_effort
  };
  return form.own_connection === undefined
    ? { provider: form.provider, ...shared }
    : { own_connection: form.own_connection, ...shared };
}

export function settingsChanged(form: ModelSettingsForm, settings: ModelSettings) {
  return JSON.stringify(settingsPayload(form)) !== JSON.stringify(settingsPayload(settingsForm(settings)));
}
