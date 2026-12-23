import { onMounted, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchLeadCompany, outreachErrorMessage } from '@/api/outreach';
import type { useSearchChannels } from './use-search-channels';
import type { useManualSearch, useSimilarSearch } from './use-search-launch';
import type { SearchPageState } from './use-search-page';

interface EntryTargets {
  channels: ReturnType<typeof useSearchChannels>;
  manual: ReturnType<typeof useManualSearch>;
  similar: ReturnType<typeof useSimilarSearch>;
}

const xfindlyKeys = ['xfindly', 'account', 'reason'];

/** 从别处带着参数进来：客户详情的“找同类”、每周简报的“去搜索”、XFindly 授权完跳回 */
export function useSearchEntry(state: SearchPageState, { channels, manual, similar }: EntryTargets) {
  const route = useRoute();
  const router = useRouter();
  const { page, canView, canEdit, canRun, load } = state;

  const text = (key: string) => {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  };

  function clearQuery(keys: string[]) {
    if (!keys.some(key => route.query[key] !== undefined)) return;
    const rest = Object.entries(route.query).filter(([key]) => !keys.includes(key));
    router.replace({ query: Object.fromEntries(rest) });
  }

  function showXfindlyResult() {
    if (text('xfindly') === 'ok') ElMessage.success(`已连接 XFindly 账号：${text('account')}`);
    else {
      const message = text('reason') || '连接 XFindly 失败';
      ElMessage({ message, type: 'error', duration: 8000, showClose: true });
    }
    const channel = page.value?.channels.find(item => item.oauth);
    if (canEdit.value && channel) {
      channels.channelsOpen.value = true;
      channels.openChannel(channel);
    } else clearQuery(xfindlyKeys);
  }

  async function openSimilarFromRoute() {
    try {
      const { id, name, country_code } = await fetchLeadCompany(text('similar'));
      similar.openSimilar({ id, name, country_code });
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    }
  }

  function applyEntry() {
    if (text('xfindly')) showXfindlyResult();
    if (!canRun.value) return;
    if (text('similar')) openSimilarFromRoute();
    if (text('product')) {
      manual.openSearch({ market: text('market'), product: text('product'), buyer_type: text('buyer_type') });
    }
  }

  // 窗口关了就去掉参数，刷新页面不会再弹一次
  const clearOnClose = (visible: Ref<boolean>, keys: string[]) =>
    watch(visible, open => {
      if (!open) clearQuery(keys);
    });
  clearOnClose(channels.channelsOpen, xfindlyKeys);
  clearOnClose(similar.similarVisible, ['similar']);
  clearOnClose(manual.searchVisible, ['market', 'product', 'buyer_type']);

  // 本页已经开着时又从别处带参数进来
  watch(
    () => [text('xfindly'), text('similar'), text('product')],
    values => {
      if (canView.value && page.value && values.some(Boolean)) applyEntry();
    }
  );

  onMounted(async () => {
    if (!canView.value) return;
    await load();
    applyEntry();
  });
}
