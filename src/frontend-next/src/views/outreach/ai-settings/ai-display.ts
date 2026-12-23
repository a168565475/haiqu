import type { AiSettings, LlmProvider } from '@/types/outreach';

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

/** 表单里的写法：接口地址是默认值时留空，没改过分级标准时显示默认标准 */
export function settingsForm(settings: AiSettings) {
  return {
    provider: (settings.provider === 'fake' ? 'fake' : 'openai') as LlmProvider,
    openai_model: settings.openai_model,
    openai_base_url: settings.openai_base_url === DEFAULT_BASE_URL ? '' : settings.openai_base_url,
    reasoning_effort: settings.reasoning_effort,
    classify_replies: settings.classify_replies,
    grading_rules: settings.grading_rules || settings.default_grading_rules
  };
}

export type AiSettingsForm = ReturnType<typeof settingsForm>;

/** 提交的写法：和默认标准一样时存空，以后默认标准更新了能跟着变 */
export function settingsPayload(form: AiSettingsForm, defaultRules: string) {
  const rules = form.grading_rules.trim();
  return {
    provider: form.provider,
    openai_model: form.openai_model.trim(),
    openai_base_url: form.openai_base_url.trim(),
    reasoning_effort: form.reasoning_effort,
    classify_replies: form.classify_replies,
    grading_rules: rules === defaultRules.trim() ? '' : rules
  };
}

export function settingsChanged(form: AiSettingsForm, settings: AiSettings) {
  const payload = settingsPayload(form, settings.default_grading_rules);
  return (
    payload.provider !== (settings.provider === 'fake' ? 'fake' : 'openai') ||
    payload.openai_model !== settings.openai_model ||
    (payload.openai_base_url || DEFAULT_BASE_URL) !== (settings.openai_base_url || DEFAULT_BASE_URL) ||
    payload.reasoning_effort !== settings.reasoning_effort ||
    payload.classify_replies !== settings.classify_replies ||
    payload.grading_rules !== settings.grading_rules
  );
}
