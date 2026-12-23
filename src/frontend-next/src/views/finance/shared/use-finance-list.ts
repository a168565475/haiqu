import { onBeforeUnmount, ref } from 'vue';
import { useListPage } from '@/hooks/use-list-page';
import type { ListPageOptions, ListResult, ListState } from '@/hooks/use-list-page';
import { isForbidden, requestMessage } from './request-error';

type FilterShape<Filters> = { [Key in keyof Filters]: string | boolean | string[] };

interface FinanceListOptions<Row, Filters> {
  filters: () => Filters;
  /** 没有查看权限时不发请求 */
  allowed: () => boolean;
  fetch: (state: ListState<Filters, string>, signal: AbortSignal) => Promise<ListResult<Row>>;
}

/**
 * 财务列表：在通用列表之上，刷新失败时保留上次结果，避免对账时数字突然消失；
 * 新请求发出时中止旧请求；接口回报无权时清空并改为无权提示。
 */
export function useFinanceList<Row, Filters extends FilterShape<Filters>>(options: FinanceListOptions<Row, Filters>) {
  const loaded = ref(false);
  const forbidden = ref(false);
  /** 列表上方的提示：刷新失败、行操作失败 */
  const notice = ref('');
  const empty: ListResult<Row> = { data: [], meta: { total: 0, total_pages: 0 } };
  let last: ListResult<Row> | undefined;
  let controller: AbortController | undefined;

  function deny() {
    forbidden.value = true;
    last = undefined;
    return empty;
  }

  async function read(state: ListState<Filters, string>) {
    controller?.abort();
    if (!options.allowed()) return deny();
    const current = new AbortController();
    controller = current;
    notice.value = '';
    try {
      const result = await options.fetch(state, current.signal);
      if (controller === current) {
        last = result;
        loaded.value = true;
        forbidden.value = false;
      }
      return result;
    } catch (error) {
      if (controller !== current) throw error;
      if (isForbidden(error)) return deny();
      if (!last) throw error;
      notice.value = `刷新失败，保留上次结果。${requestMessage(error)}`;
      return last;
    }
  }

  const list = useListPage<Row, Filters>({
    filters: options.filters,
    ordering: '',
    fetch: read,
    errorMessage: error => requestMessage(error),
    refreshOnReturn: true
  } as ListPageOptions<Row, Filters, string>);

  onBeforeUnmount(() => {
    controller?.abort();
    controller = undefined;
  });

  return { ...list, loaded, forbidden, notice };
}
