import { reactive, ref } from 'vue';
import { fetchSubjectTree } from '@/api/financeSubjects';
import type { FinanceSubject } from '@/types/financeSubjects';
import { requestMessage } from '../shared/request-error';

const PAGE_SIZE = 20;

/** 新增科目时的上级选项：费用类型和一级科目各自分页，逐页追加 */
export function useParentOptions() {
  const rootId = ref('');
  const roots = ref<FinanceSubject[]>([]);
  const parents = ref<FinanceSubject[]>([]);
  const rootTotal = ref(0);
  const parentTotal = ref(0);
  const optionLoading = reactive({ root: false, parent: false });
  const optionError = ref('');
  const lists = {
    root: { rows: roots, total: rootTotal, page: 1, request: 0 },
    parent: { rows: parents, total: parentTotal, page: 1, request: 0 }
  };

  function cancel(kind: 'root' | 'parent') {
    lists[kind].request += 1;
    optionLoading[kind] = false;
  }

  function resetOptions() {
    cancel('root');
    cancel('parent');
    rootId.value = '';
    roots.value = [];
    parents.value = [];
    optionError.value = '';
  }

  async function loadOptions(kind: 'root' | 'parent', more = false) {
    const list = lists[kind];
    list.request += 1;
    const { request } = list;
    const page = more ? list.page + 1 : 1;
    optionLoading[kind] = true;
    optionError.value = '';
    try {
      const result = await fetchSubjectTree({
        page,
        page_size: PAGE_SIZE,
        ...(kind === 'parent' ? { parent_id: rootId.value } : {})
      });
      if (request !== list.request) return;
      list.rows.value = more ? [...list.rows.value, ...result.data] : result.data;
      list.page = page;
      list.total.value = result.meta.total;
    } catch (error) {
      if (request === list.request) optionError.value = requestMessage(error);
    } finally {
      if (request === list.request) optionLoading[kind] = false;
    }
  }

  function clearParents() {
    cancel('parent');
    parents.value = [];
  }

  function retryOptions() {
    loadOptions('root');
    if (rootId.value) loadOptions('parent');
  }

  return {
    rootId,
    roots,
    parents,
    rootTotal,
    parentTotal,
    optionLoading,
    optionError,
    loadOptions,
    retryOptions,
    resetOptions,
    clearParents
  };
}
