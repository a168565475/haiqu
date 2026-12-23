import { computed, ref } from 'vue';

interface OrderedList<Ordering extends string> {
  state: { ordering: Ordering };
  changeOrdering: (ordering?: Ordering) => Promise<void>;
  reset: () => Promise<void>;
}

interface SortEvent {
  prop: string | null;
  order: 'ascending' | 'descending' | null;
}

/** 表头箭头和「排序」下拉是同一个条件，改哪边另一边都要跟着变 */
export function useTableOrder<Ordering extends string>(list: OrderedList<Ordering>) {
  /** 表格只在创建时读默认排序，从下拉改排序后要重建表格 */
  const tableKey = ref(0);
  const defaultSort = computed(() => {
    const { ordering } = list.state;
    return {
      prop: ordering.replace(/^-/, ''),
      order: ordering.startsWith('-') ? ('descending' as const) : ('ascending' as const)
    };
  });

  function handleSortChange({ prop, order }: SortEvent) {
    if (!prop || !order) return;
    const next = (order === 'descending' ? `-${prop}` : prop) as Ordering;
    if (next !== list.state.ordering) list.changeOrdering(next);
  }

  function changeOrdering(ordering: Ordering) {
    const request = list.changeOrdering(ordering);
    tableKey.value += 1;
    return request;
  }

  function reset() {
    const request = list.reset();
    tableKey.value += 1;
    return request;
  }

  return { tableKey, defaultSort, handleSortChange, changeOrdering, reset };
}
