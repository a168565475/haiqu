import type { ModelInput, ModelPage } from '@/api/ai-models';
import type { AiConnectionTest, AiModelOption, LlmProvider } from '@/types/outreach';

export const DEFAULT_BASE_URL = 'https://api.openai.com/v1';

const reasoningLabels: Record<string, string> = {
  '': '默认',
  none: '不思考',
  low: '低',
  medium: '中',
  high: '高',
  xhigh: '很高',
  max: '最高'
};
export const reasoningLabel = (value: string) => reasoningLabels[value] || value;

export const providerName = (provider: string) => (provider === 'deepseek' ? 'DeepSeek' : 'OpenAI');

const keyErrors: Record<string, string> = {
  QUOTA_EXCEEDED: '额度用完',
  AUTH_FAILED: 'Key 无效或被停用',
  KEY_DECRYPT_FAILED: '无法解密，请重填',
  MODEL_NOT_FOUND: '型号不可用',
  CONNECTION_FAILED: '连不上'
};
export const keyErrorLabel = (code: string) => keyErrors[code] || code;

/** 余额低于这个数（元）时标红 */
export const LOW_BALANCE = 30;

export function money(value: number | null | undefined, digits = 2) {
  return value === null || value === undefined ? '—' : `¥${Number(value).toFixed(digits)}`;
}

export function tokens(value: number) {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  return value >= 10_000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

type ModelSettings = ModelPage['settings'];

/** 表单里的写法：接口地址是默认值时留空 */
export function settingsForm(settings: ModelSettings) {
  return {
    provider: (['fake', 'deepseek'].includes(settings.provider) ? settings.provider : 'openai') as LlmProvider,
    openai_model: settings.openai_model,
    openai_base_url: settings.openai_base_url === DEFAULT_BASE_URL ? '' : settings.openai_base_url,
    reasoning_effort: settings.reasoning_effort,
    own_connection: settings.own_connection,
    write_provider: settings.write_provider,
    search_provider: settings.search_provider,
    write_model: settings.write_model ?? '',
    write_effort: settings.write_effort ?? '',
    deepseek_model: settings.deepseek_model ?? '',
    deepseek_effort: settings.deepseek_effort ?? ''
  };
}

export type ModelSettingsForm = ReturnType<typeof settingsForm>;

/** 有 own_connection 的是企业智能体，才有 DeepSeek 那几项 */
export function settingsPayload(form: ModelSettingsForm): ModelInput {
  const shared = {
    openai_model: form.openai_model.trim(),
    openai_base_url: form.openai_base_url.trim(),
    reasoning_effort: form.reasoning_effort
  };
  if (form.own_connection === undefined) {
    const { provider, write_provider, search_provider, write_model, write_effort } = form;
    return {
      provider,
      ...shared,
      write_provider,
      search_provider,
      write_model: write_model || undefined,
      write_effort: write_effort || undefined
    };
  }
  const { provider, own_connection, deepseek_model, deepseek_effort } = form;
  return { provider, own_connection, ...shared, deepseek_model, deepseek_effort };
}

export function settingsChanged(form: ModelSettingsForm, settings: ModelSettings) {
  return JSON.stringify(settingsPayload(form)) !== JSON.stringify(settingsPayload(settingsForm(settings)));
}

/** 型号后面跟的价格：输入 / 输出，每百万 tokens。OpenAI 按汇率换来的留两位小数，DeepSeek 本来就是人民币价 */
export function modelLabel(item: AiModelOption, provider: string) {
  const price = (value: number) => (provider === 'deepseek' ? Number(value) : Number(value).toFixed(2));
  return `${item.name} ¥${price(item.input_price_cny)} / ¥${price(item.output_price_cny)}`;
}

/** 测通以后的一句话。沿用获客的时，接口不说用的是哪个 Key */
export function testLine(result: AiConnectionTest) {
  const key = result.key_name ? `「${result.key_name}」` : '获客的 Key';
  const parts = [`用的是${key}`, `型号 ${result.model}`, `${(result.latency_ms / 1000).toFixed(1)} 秒`];
  if (result.balance) parts.push(`账号余额 ${result.balance}`);
  return `连接正常：${parts.join('，')}`;
}
