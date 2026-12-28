import type { ApiDataResponse } from '@/types/customer';
import type {
  AiConnectionTest,
  AiKeyInput,
  AiModelOption,
  AiSettingsInput,
  AiSettingsPage,
  Versioned
} from '@/types/outreach';
import {
  createAiKey,
  deleteAiKey,
  fetchAiKeyBalance,
  fetchAiSettings,
  testAiConnection,
  updateAiKey,
  updateAiSettings
} from './outreach';
import { apiClient } from './request';

/** 各用各的连接，互不借用 */
export type AiModule = 'outreach' | 'assistant';

type SharedSettings = Pick<
  AiSettingsPage['settings'],
  | 'provider'
  | 'openai_model'
  | 'openai_base_url'
  | 'reasoning_effort'
  | 'env_key_available'
  | 'updated_at'
  | 'updated_by_name'
>;

/** 只有获客有：写信那几样可以单独换一家，换了再选型号和思考强度 */
interface OutreachOnly {
  write_provider?: 'openai' | 'deepseek';
  search_provider?: 'openai' | 'deepseek';
  write_model?: string;
  write_effort?: string;
  classify_replies?: boolean;
}

/** 只有企业智能体有：own_connection 关着时沿用获客的 Key 和地址；DeepSeek 的选择另存，换来换去不用重填 */
interface AssistantOnly {
  own_connection?: boolean;
  deepseek_model?: string;
  deepseek_effort?: string;
}

export interface ModelPage extends Omit<AiSettingsPage, 'settings'> {
  settings: SharedSettings & AssistantOnly & OutreachOnly;
  deepseek_models?: AiModelOption[];
  deepseek_efforts?: string[];
}

export type ModelInput = Pick<
  AiSettingsInput,
  | 'provider'
  | 'openai_model'
  | 'openai_base_url'
  | 'reasoning_effort'
  | 'write_provider'
  | 'search_provider'
  | 'write_model'
  | 'write_effort'
> &
  AssistantOnly;

export interface ModelClient {
  fetch: () => Promise<Versioned<ModelPage>>;
  update: (payload: ModelInput, etag: string) => Promise<Versioned<ModelPage>>;
  test: (keyId?: string) => Promise<AiConnectionTest>;
  createKey: (payload: { name: string; api_key: string; provider: string }) => Promise<Versioned<ModelPage>>;
  updateKey: (id: string, payload: AiKeyInput, version: string) => Promise<Versioned<ModelPage>>;
  deleteKey: (id: string, version: string) => Promise<Versioned<ModelPage>>;
  /** 当场查账号还剩多少，像 ¥366.02；查不到是空的。只有 DeepSeek 查得到 */
  balance?: (id: string) => Promise<string>;
}

const base = '/api/v1/assistant/model-settings';
const keyUrl = (id: string) => `${base}/keys/${encodeURIComponent(id)}/`;
const match = (version: string) => ({ headers: { 'If-Match': version } });

async function versioned(
  request: Promise<{ data: ApiDataResponse<ModelPage>; headers: Record<string, unknown> }>
): Promise<Versioned<ModelPage>> {
  const response = await request;
  return { data: response.data.data, etag: (response.headers.etag as string | undefined) ?? null };
}

export const modelClients: Record<AiModule, ModelClient> = {
  outreach: {
    fetch: () => fetchAiSettings(),
    update: (payload, etag) => updateAiSettings(payload, etag),
    test: keyId => testAiConnection(keyId),
    createKey: payload => createAiKey(payload),
    updateKey: (id, payload, version) => updateAiKey(id, payload, version),
    deleteKey: (id, version) => deleteAiKey(id, version),
    balance: id => fetchAiKeyBalance(id)
  },
  assistant: {
    fetch: () => versioned(apiClient.get(`${base}/`) as never),
    update: (payload, etag) => versioned(apiClient.patch(`${base}/settings/`, payload, match(etag)) as never),
    // 连通测试最多要等三次请求，放宽超时
    test: async keyId =>
      (
        await apiClient.post<ApiDataResponse<AiConnectionTest>>(`${base}/test/`, keyId ? { key_id: keyId } : {}, {
          timeout: 150_000
        })
      ).data.data,
    createKey: payload => versioned(apiClient.post(`${base}/keys/`, payload) as never),
    updateKey: (id, payload, version) => versioned(apiClient.patch(keyUrl(id), payload, match(version)) as never),
    deleteKey: (id, version) => versioned(apiClient.delete(keyUrl(id), match(version)) as never),
    balance: async id =>
      (await apiClient.get<ApiDataResponse<{ balance: string }>>(`${keyUrl(id)}balance/`)).data.data.balance
  }
};
