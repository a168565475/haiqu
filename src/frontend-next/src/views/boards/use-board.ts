import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue';
import { apiErrorMessage } from '@/utils/api-error';
import type { BoardSection } from '@/types/boards';

const refreshInterval = 60_000;

/** 内容没变的部分沿用原对象，表格不会每分钟跳回第一行，图表也不重画 */
function keepUnchanged<T extends object>(previous: T | undefined, next: T): T {
  if (!previous) return next;
  const merged = { ...next };
  (Object.keys(next) as Array<keyof T>).forEach(key => {
    if (JSON.stringify(previous[key]) === JSON.stringify(next[key])) merged[key] = previous[key];
  });
  return merged;
}

/** 看板数据：打开时读取，之后每分钟更新；读取失败时保留上次的数据并说明 */
export function useBoard<T extends object>(load: (signal: AbortSignal) => Promise<T>) {
  const data = shallowRef<T>();
  const error = ref('');
  const updatedAt = ref<Date>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let request: AbortController | undefined;
  let requestedAt = 0;

  async function refresh() {
    clearTimeout(timer);
    request?.abort();
    const current = new AbortController();
    request = current;
    requestedAt = Date.now();
    try {
      const next = await load(current.signal);
      if (current.signal.aborted) return;
      data.value = keepUnchanged(data.value, next);
      updatedAt.value = new Date();
      error.value = '';
    } catch (reason) {
      if (current.signal.aborted) return;
      error.value = apiErrorMessage(reason, { fallback: '看板数据读取失败，稍后自动重试。' });
    }
    timer = setTimeout(tick, refreshInterval);
  }

  /** 页面在后台时不请求，切回来再补 */
  function tick() {
    if (!document.hidden) refresh();
  }

  function onVisible() {
    if (!document.hidden && Date.now() - requestedAt >= refreshInterval) refresh();
  }

  onMounted(() => {
    refresh();
    document.addEventListener('visibilitychange', onVisible);
  });
  onBeforeUnmount(() => {
    clearTimeout(timer);
    request?.abort();
    document.removeEventListener('visibilitychange', onVisible);
  });

  /** 这一块暂时没有内容可显示的原因；能显示时为空 */
  function blocked(section: BoardSection<unknown> | undefined, subject: string) {
    if (!data.value) return error.value || '正在读取…';
    return section?.state === 'FORBIDDEN' ? `当前账号没有查看${subject}的权限` : '';
  }

  const status = computed(() => ({ updatedAt: updatedAt.value, error: error.value }));
  return { data, status, blocked, refresh };
}
