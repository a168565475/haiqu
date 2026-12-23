import { onBeforeUnmount, ref } from 'vue';
import { fetchConsumableMovements, fetchConsumableStock } from '@/api/consumables';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { ConsumableMovement, ConsumableStock } from '@/types/consumables';

export type MovementDirection = '' | 'IN' | 'OUT';

/** 左侧耗材汇总、右侧所选耗材的收发明细，各自分页 */
export function useConsumables() {
  const stock = ref<ConsumableStock[]>([]);
  const stockPage = ref(1);
  const stockTotal = ref(0);
  const stockLoading = ref(false);
  const stockError = ref('');

  const historyItem = ref<ConsumableStock>();
  const historyDirection = ref<MovementDirection>('');
  const history = ref<ConsumableMovement[]>([]);
  const historyPage = ref(1);
  const historyTotal = ref(0);
  const historyLoading = ref(false);
  const historyError = ref('');

  let stockRequest = 0;
  let historyRequest = 0;

  async function loadHistory() {
    if (!historyItem.value) return;
    historyRequest += 1;
    const request = historyRequest;
    historyLoading.value = true;
    historyError.value = '';
    try {
      const result = await fetchConsumableMovements(
        historyItem.value.id,
        historyPage.value,
        historyDirection.value || undefined
      );
      if (request !== historyRequest) return;
      history.value = result.data;
      historyTotal.value = result.meta.total;
    } catch (error) {
      if (request === historyRequest) historyError.value = workbenchErrorMessage(error, '读取耗材收发记录');
    } finally {
      if (request === historyRequest) historyLoading.value = false;
    }
  }

  function showHistory(item: ConsumableStock) {
    const sameItem = historyItem.value?.id === item.id;
    historyItem.value = item;
    if (!sameItem) {
      historyDirection.value = '';
      history.value = [];
      historyTotal.value = 0;
      historyPage.value = 1;
    }
    return loadHistory();
  }

  function changeHistoryDirection(direction: MovementDirection) {
    if (!historyItem.value || historyDirection.value === direction) return;
    historyDirection.value = direction;
    historyPage.value = 1;
    loadHistory();
  }

  function changeHistoryPage(page: number) {
    historyPage.value = page;
    return loadHistory();
  }

  async function loadStock() {
    stockRequest += 1;
    const request = stockRequest;
    stockLoading.value = true;
    stockError.value = '';
    try {
      const result = await fetchConsumableStock(stockPage.value);
      if (request !== stockRequest) return;
      stock.value = result.data;
      stockTotal.value = result.meta.total;
      const matched = stock.value.find(item => item.id === historyItem.value?.id);
      if (matched) historyItem.value = matched;
      else if (!historyItem.value && stock.value[0]) showHistory(stock.value[0]);
    } catch (error) {
      if (request === stockRequest) stockError.value = workbenchErrorMessage(error, '读取耗材库存');
    } finally {
      if (request === stockRequest) stockLoading.value = false;
    }
  }

  function changeStockPage(page: number) {
    stockPage.value = page;
    return loadStock();
  }

  /** 登记收发后，汇总和正在看的明细都要更新 */
  async function reloadAfterSave() {
    await loadStock();
    loadHistory();
  }

  onBeforeUnmount(() => {
    stockRequest += 1;
    historyRequest += 1;
  });

  return {
    stock,
    stockPage,
    stockTotal,
    stockLoading,
    stockError,
    loadStock,
    changeStockPage,
    historyItem,
    historyDirection,
    history,
    historyPage,
    historyTotal,
    historyLoading,
    historyError,
    loadHistory,
    showHistory,
    changeHistoryDirection,
    changeHistoryPage,
    reloadAfterSave
  };
}
