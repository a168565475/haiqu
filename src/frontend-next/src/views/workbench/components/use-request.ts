import { ref, shallowRef, watch } from 'vue';
import type { WatchSource } from 'vue';
import { workbenchErrorMessage } from '@/utils/workbench';

/**
 * 工作台各区块各自读取数据：条件变化就中止上一次请求并清空旧内容，只采用最后一次的结果。
 * action 用来拼报错，例如“加载采购工作台失败，请稍后重试”。
 */
export function useRequest<Result>(
  sources: WatchSource[],
  load: (signal: AbortSignal) => Promise<Result>,
  action: string
) {
  const data = shallowRef<Result | null>(null);
  const error = ref('');
  const revision = ref(0);
  let quiet = false;

  watch(
    [...sources, revision],
    async (_values, _previous, onCleanup) => {
      const request = new AbortController();
      onCleanup(() => request.abort());
      if (!quiet) data.value = null;
      quiet = false;
      error.value = '';
      try {
        const result = await load(request.signal);
        if (!request.signal.aborted) data.value = result;
      } catch (cause) {
        if (!request.signal.aborted) error.value = workbenchErrorMessage(cause, action);
      }
    },
    { immediate: true }
  );

  function retry() {
    revision.value += 1;
  }

  /** 重新读取，读到之前保留旧内容，页面不闪 */
  function refresh() {
    quiet = true;
    retry();
  }

  return { data, error, retry, refresh };
}
