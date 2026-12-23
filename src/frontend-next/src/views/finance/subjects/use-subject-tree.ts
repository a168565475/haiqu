import { ref } from 'vue';
import { isCancel } from 'axios';
import { fetchFinanceSubject, fetchSubjectTree } from '@/api/financeSubjects';
import type { FinanceSubject } from '@/types/financeSubjects';
import { httpStatus, requestMessage } from '../shared/request-error';

/** 上级分类维护窗口：按层展开，只显示当前上级的直接子项 */
export function useSubjectTree() {
  const treeOpen = ref(false);
  const treeRows = ref<FinanceSubject[]>([]);
  const treePage = ref(1);
  const treePageSize = ref(20);
  const treeTotal = ref(0);
  const treeLoading = ref(false);
  const treeError = ref('');
  const branch = ref<FinanceSubject[]>([]);
  let controller: AbortController | undefined;

  async function loadTree() {
    controller?.abort();
    const current = new AbortController();
    controller = current;
    treeLoading.value = true;
    treeError.value = '';
    const parent = branch.value.at(-1);
    try {
      const result = await fetchSubjectTree(
        { page: treePage.value, page_size: treePageSize.value, ...(parent ? { parent_id: parent.id } : {}) },
        current.signal
      );
      if (controller !== current) return;
      treeRows.value = result.data;
      treeTotal.value = result.meta.total;
    } catch (error) {
      if (controller === current && !isCancel(error)) treeError.value = requestMessage(error);
    } finally {
      if (controller === current) treeLoading.value = false;
    }
  }

  function showBranch(path: FinanceSubject[]) {
    branch.value = path;
    treePage.value = 1;
    treeRows.value = [];
    return loadTree();
  }

  function openTree() {
    treeOpen.value = true;
    return showBranch([]);
  }

  const navigateTree = (index: number) => showBranch(branch.value.slice(0, index));
  const expandTree = (row: FinanceSubject) => showBranch([...branch.value, row]);

  function changeTreePage(page: number) {
    treePage.value = page;
    return loadTree();
  }

  function changeTreePageSize(size: number) {
    treePageSize.value = size;
    return changeTreePage(1);
  }

  /** 上级改名、启停后重新读取导航路径，避免窗口里的标题和主列表不同步 */
  async function refreshTree() {
    if (!treeOpen.value) return;
    try {
      branch.value = await Promise.all(branch.value.map(node => fetchFinanceSubject(node.id)));
    } catch (error) {
      if (httpStatus(error) !== 404) {
        treeError.value = requestMessage(error);
        return;
      }
      branch.value = [];
      treePage.value = 1;
    }
    await loadTree();
  }

  return {
    treeOpen,
    treeRows,
    treePage,
    treePageSize,
    treeTotal,
    treeLoading,
    treeError,
    branch,
    loadTree,
    openTree,
    navigateTree,
    expandTree,
    changeTreePage,
    changeTreePageSize,
    refreshTree
  };
}

export type SubjectTree = ReturnType<typeof useSubjectTree>;
