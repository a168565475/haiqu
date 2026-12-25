import type { ApiDataResponse } from '@/types/customer';
import type { AiConnectionTest, AiKeyInput, AiSettingsInput, AiSettingsPage, Versioned } from '@/types/outreach';
import { createAiKey, deleteAiKey, fetchAiSettings, testAiConnection, updateAiKey, updateAiSettings } from './outreach';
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

/** own_connection 只有企业智能体有：关着时沿用获客的 Key 和地址 */
export interface ModelPage extends Omit<AiSettingsPage, 'settings'> {
  settings: SharedSettings & { own_connection?: boolean };
}

export type ModelInput = Pick<AiSettingsInput, 'provider' | 'openai_model' | 'openai_base_url' | 'reasoning_effort'> & {
  own_connection?: boolean;
};

export interface ModelClient {
  fetch: () => Promise<Versioned<ModelPage>>;
  update: (payload: ModelInput, etag: string) => Promise<Versioned<ModelPage>>;
  test: (keyId?: string) => Promise<AiConnectionTest>;
  createKey: (payload: { name: string; api_key: string }) => Promise<Versioned<ModelPage>>;
  updateKey: (id: string, payload: AiKeyInput, version: string) => Promise<Versioned<ModelPage>>;
  deleteKey: (id: string, version: string) => Promise<Versioned<ModelPage>>;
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
    deleteKey: (id, version) => deleteAiKey(id, version)
  },
  assistant: {
    fetch: () => versioned(apiClient.get(`${base}/`) as never),
    update: (payload, etag) => versioned(apiClient.patch(`${base}/settings/`, payload, match(etag)) as never),
    // 连通测试最多要等两次 OpenAI 请求，放宽超时
    test: async keyId =>
      (
        await apiClient.post<ApiDataResponse<AiConnectionTest>>(`${base}/test/`, keyId ? { key_id: keyId } : {}, {
          timeout: 150_000
        })
      ).data.data,
    createKey: payload => versioned(apiClient.post(`${base}/keys/`, payload) as never),
    updateKey: (id, payload, version) => versioned(apiClient.patch(keyUrl(id), payload, match(version)) as never),
    deleteKey: (id, version) => versioned(apiClient.delete(keyUrl(id), match(version)) as never)
  }
};
