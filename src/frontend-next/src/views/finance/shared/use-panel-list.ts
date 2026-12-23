import { onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import type { WatchSource } from 'vue';
import { isCancel } from 'axios';
import { onPageReturn } from '@/composables/usePageActive';
import { loadMessage } from './request-error';

interface PanelResult<Row> {
  data: Row[];
  meta: { total: number; page_size?: number };
}

interface PanelOptions<Row, Result extends PanelResult<Row>> {
  /** 查询条件；任何一项变化都回到第一页重新读取 */
  watch: WatchSource<unknown>;
  fetch: (page: number, signal: AbortSignal) => Promise<Result>;
  errorText: string;
  /** 列表没显示时不读取 */
  enabled?: () => boolean;
}

/** 页内列表：读取、翻页、重试，只采用最后一次的结果；切回本页时刷新 */
export function usePanelList<Row, Result extends PanelResult<Row> = PanelResult<Row>>(
  options: PanelOptions<Row, Result>
) {
  const rows = shallowRef<Row[]>([]);
  const meta = shallowRef<Result['meta']>();
  const total = ref(0);
  const page = ref(1);
  const pageSize = ref(20);
  const loading = ref(false);
  const error = ref('');
  let controller: AbortController | undefined;

  async function reload() {
    controller?.abort();
    if (options.enabled && !options.enabled()) return;
    const request = new AbortController();
    controller = request;
    loading.value = true;
    error.value = '';
    try {
      const result = await options.fetch(page.value, request.signal);
      if (controller !== request) return;
      rows.value = result.data;
      meta.value = result.meta;
      total.value = result.meta.total;
      pageSize.value = result.meta.page_size ?? pageSize.value;
    } catch (cause) {
      if (controller === request && !isCancel(cause)) error.value = loadMessage(cause, options.errorText);
    } finally {
      if (controller === request) loading.value = false;
    }
  }

  function changePage(value: number) {
    page.value = value;
    return reload();
  }

  watch(
    [options.watch, () => options.enabled?.() ?? true],
    () => {
      // 换了条件就不再显示旧条件的行，免得对着旧行点作废
      rows.value = [];
      changePage(1);
    },
    { immediate: true }
  );
  onPageReturn(reload);
  onBeforeUnmount(() => {
    controller?.abort();
    controller = undefined;
  });

  return { rows, meta, total, page, pageSize, loading, error, reload, changePage };
}
