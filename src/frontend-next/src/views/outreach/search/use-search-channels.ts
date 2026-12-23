import { computed, reactive, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  createSearchChannel,
  deleteSearchChannel,
  outreachErrorMessage,
  testSearchChannel,
  updateSearchChannel
} from '@/api/outreach';
import type { SearchChannel, SearchChannelInput, SearchChannelKind } from '@/types/outreach';
import type { SearchPageState } from './use-search-page';

/** 渠道列表和单个渠道的设置窗口 */
export function useSearchChannels({ page, busy, dirty, apply, load, run }: SearchPageState) {
  const channelsOpen = ref(false);
  const channelVisible = ref(false);
  const channelError = ref('');
  const channelEditing = ref<SearchChannel | null>(null);
  const channelForm = reactive({
    name: '',
    kind: 'IMPORT' as SearchChannelKind,
    url: '',
    daily_limit: 0,
    monthly_limit: 0,
    price_per_1k: ''
  });
  const credentialForm = ref<Record<string, string>>({});
  /** 查联系人的渠道：按查询次数限额，没有单价 */
  const isFinder = computed(() =>
    Boolean(channelEditing.value?.credential_fields?.length || channelEditing.value?.oauth)
  );

  async function changeChannel(channel: SearchChannel, payload: SearchChannelInput, errorTo?: Ref<string>) {
    const result = await run(channel.id, () => updateSearchChannel(channel.id, payload, channel.version), { errorTo });
    if (result) apply(result, dirty.value);
    else await load(true);
    return Boolean(result);
  }

  async function testChannel(channel: SearchChannel) {
    busy.value = `test-${channel.id}`;
    try {
      const result = await testSearchChannel(channel.id);
      if (result.ok) ElMessage.success(result.message);
      else ElMessage.error(result.message);
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      busy.value = '';
      await load(true);
    }
  }

  async function removeChannel(channel: SearchChannel) {
    try {
      await ElMessageBox.confirm(`删除「${channel.name}」？`, '删除渠道', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消'
      });
    } catch {
      return;
    }
    const result = await run(channel.id, () => deleteSearchChannel(channel.id), { success: '已删除' });
    if (result) apply(result, dirty.value);
  }

  function openChannel(channel: SearchChannel | null) {
    channelEditing.value = channel;
    channelError.value = '';
    Object.assign(channelForm, {
      name: channel?.name || '',
      kind: channel?.kind || 'IMPORT',
      url: channel?.url || '',
      daily_limit: channel?.daily_limit || 0,
      monthly_limit: channel?.monthly_limit || 0,
      price_per_1k: channel?.price_per_1k ?? ''
    });
    credentialForm.value = Object.fromEntries((channel?.credential_fields ?? []).map(field => [field, '']));
    channelVisible.value = true;
  }

  async function createChannel() {
    const name = channelForm.name.trim();
    if (!name) {
      ElMessage.warning('请填名称');
      return;
    }
    const payload = { name, kind: channelForm.kind, url: channelForm.url.trim() };
    const result = await run('new-channel', () => createSearchChannel(payload), { errorTo: channelError });
    if (!result) return;
    apply(result, dirty.value);
    channelVisible.value = false;
  }

  /** 只提交填了的密钥；第一次设置必须填全，返回 null 表示没填全 */
  function finderPayload(channel: SearchChannel): SearchChannelInput | null {
    const limits = { daily_limit: channelForm.daily_limit, monthly_limit: channelForm.monthly_limit };
    if (channel.oauth) return limits;
    const filled = Object.entries(credentialForm.value).flatMap(([key, value]) =>
      value.trim() ? [[key, value.trim()]] : []
    );
    if (!channel.has_credentials && filled.length < channel.credential_fields.length) return null;
    return filled.length ? { ...limits, credentials: Object.fromEntries(filled) } : limits;
  }

  function channelPayload(channel: SearchChannel): SearchChannelInput | null {
    if (isFinder.value) return finderPayload(channel);
    if (channel.automated) {
      const { daily_limit, monthly_limit, price_per_1k: price } = channelForm;
      return { daily_limit, monthly_limit, price_per_1k: price === '' ? null : String(price) };
    }
    const url = channelForm.url.trim();
    return channel.is_builtin ? { url } : { url, name: channelForm.name.trim() };
  }

  async function saveChannel() {
    const channel = channelEditing.value;
    if (!channel) {
      await createChannel();
      return;
    }
    const payload = channelPayload(channel);
    if (!payload) {
      ElMessage.warning('请把密钥填全');
      return;
    }
    if (await changeChannel(channel, payload, channelError)) channelVisible.value = false;
  }

  return {
    channelsOpen,
    channelVisible,
    channelError,
    channelEditing,
    channelForm,
    credentialForm,
    isFinder,
    /** 已连接账号的列表跟着整页数据刷新，不用打开窗口时的旧内容 */
    oauthChannel: computed(
      () => page.value?.channels.find(item => item.oauth && item.id === channelEditing.value?.id) ?? null
    ),
    changeChannel,
    testChannel,
    removeChannel,
    openChannel,
    saveChannel
  };
}
