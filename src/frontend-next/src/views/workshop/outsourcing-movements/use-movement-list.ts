import { computed, onBeforeUnmount } from 'vue';
import { fetchOutsourcingMovements } from '@/api/outsourcingMovements';
import { useListPage } from '@/hooks/use-list-page';
import { workbenchErrorMessage } from '@/utils/workbench';
import type {
  OutsourcingMovementDirection,
  OutsourcingMovementProcess,
  OutsourcingMovementRow
} from '@/types/outsourcingMovements';

/** 空串表示默认值：外协发出、全部工序 */
const emptyFilters = () => ({ direction: '', process: '', task_number: '' });

export const processLabels: Record<OutsourcingMovementProcess, string> = { SEWING: '车缝', SCREEN_PRINTING: '丝印' };

const toDirection = (value: string): OutsourcingMovementDirection => (value === 'receipt' ? 'receipt' : 'dispatch');
const toProcess = (value: string): OutsourcingMovementProcess | '' =>
  value === 'SEWING' || value === 'SCREEN_PRINTING' ? value : '';

export function useMovementList() {
  let request: AbortController | undefined;

  const list = useListPage<OutsourcingMovementRow, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    fetch({ filters, page, pageSize }) {
      request?.abort();
      request = new AbortController();
      // 接口支持每页条数，只是共用的参数类型没有写出来
      const params = {
        task_number: filters.task_number,
        direction: toDirection(filters.direction),
        process: toProcess(filters.process),
        page,
        page_size: pageSize
      };
      return fetchOutsourcingMovements(params, request.signal);
    },
    errorMessage: error => workbenchErrorMessage(error, '查询外协收发')
  });
  const { draft, state } = list;

  /** 切换方向或工序立即查询，沿用已经查询过的任务单号，不带上还没查询的输入 */
  function applyNow(key: 'direction' | 'process', value: string) {
    draft[key] = value;
    state.filters[key] = value;
    state.page = 1;
    list.rows.value = [];
    list.total.value = 0;
    list.load();
  }

  const direction = computed({
    get: () => toDirection(state.filters.direction),
    set: value => applyNow('direction', value === 'dispatch' ? '' : value)
  });
  const process = computed({
    get: () => toProcess(state.filters.process),
    set: value => applyNow('process', value)
  });

  /** 重置只清条件，不离开当前页签 */
  function reset() {
    Object.assign(draft, emptyFilters(), { direction: state.filters.direction });
    return list.search();
  }

  onBeforeUnmount(() => request?.abort());

  return { ...list, direction, process, reset };
}
