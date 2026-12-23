import { onBeforeUnmount, onMounted } from 'vue';
import { isCancel } from 'axios';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { parsePendingRecord } from './pending-record';
import { errorText } from './plan-text';
import { useCatalog } from './use-catalog';
import { useFieldFocus } from './use-field-focus';
import { useFormState } from './use-form-state';
import { usePlanLines } from './use-plan-lines';
import { usePlanPayload } from './use-plan-payload';
import { usePlanSelection } from './use-plan-selection';
import { usePlanSources } from './use-plan-sources';
import { usePlanTable } from './use-plan-table';
import { usePlanTotals } from './use-plan-totals';
import { usePlanValidation } from './use-plan-validation';
import { usePowderLines } from './use-powder-lines';
import { usePrintPieces } from './use-print-pieces';
import { useSavePlan } from './use-save-plan';
import { useSharedTerms } from './use-shared-terms';

/** 新建委外总单：把各部分接起来，并负责进入页面时恢复上次没确认的提交 */
export function useTubeOrderForm() {
  const state = useFormState();
  const { entry, route, router, owned, session, options, taskId, productId, productIds, source } = state;
  const { sendDate, returnDate, remark, loading, saving, error, pending, storageError, legacyRequest } = state;
  // 带出的外发日期不算填写；选了任务和产品以后才有内容可丢
  const { markSaved } = useUnsavedChanges(
    () => [
      [taskId.value, productIds.value, returnDate.value, remark.value],
      state.rows.value,
      [...state.productDrafts.value.values()].map(draft => draft.rows)
    ],
    () => !loading.value && !state.sourceLoading.value
  );

  const catalog = useCatalog(state);
  const lines = usePlanLines(state, catalog);
  const pieces = usePrintPieces(state, catalog, lines);
  const focus = useFieldFocus(state, pieces);
  const terms = useSharedTerms(state, { catalog, lines, focus });
  const powder = usePowderLines(state, lines);
  const table = usePlanTable(state, catalog, lines);
  const totals = usePlanTotals(state, { catalog, lines, terms });
  const sources = usePlanSources(state, catalog, lines);
  const selection = usePlanSelection(state, { catalog, lines, pieces, focus, sources });
  const validation = usePlanValidation(state, { catalog, lines, terms, totals });
  const payload = usePlanPayload(state, { catalog, lines, terms });
  const order = useSavePlan(state, {
    catalog,
    lines,
    sources,
    selection,
    validation,
    payload,
    onSaved: markSaved,
    reopen: () => initialize()
  });

  /** 待核对请求或链接里带来的产品 */
  function presetProduct() {
    const { schedule_product_id: queried, product_line_id: queriedLine } = route.query;
    const scheduleId = pending.value?.schedule_product_id || (typeof queried === 'string' ? queried : '');
    const lineId = entry.printEntry && (pending.value?.product_line_id || queriedLine);
    for (const item of catalog.tasks.value) {
      const found = item.products.find(candidate =>
        lineId ? candidate.id === lineId : scheduleId && candidate.schedule_product_id === scheduleId
      );
      if (found) {
        taskId.value = item.id;
        productId.value = found.id;
        return;
      }
    }
  }

  function pendingProductIds() {
    return (pending.value?.products ?? []).flatMap(group =>
      catalog.products.value
        .filter(candidate =>
          group.product_line_id
            ? candidate.id === group.product_line_id
            : candidate.schedule_product_id === group.schedule_product_id
        )
        .map(candidate => candidate.id)
    );
  }

  async function initialize() {
    if (!owned.isCurrent()) return;
    loading.value = true;
    error.value = '';
    try {
      owned.assertCurrent();
      const result = await order.fetchOptions(!pending.value);
      owned.assertCurrent();
      options.value = result;
      presetProduct();
      if (catalog.productPicker.value) loading.value = false;
      if (pending.value?.products) {
        productIds.value = pendingProductIds();
        await sources.refreshPlanSources();
      } else {
        await sources.loadSource(false);
        if (!taskId.value && catalog.tasks.value.length) await focus.openPlanSelect('task');
      }
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return;
      error.value = errorText(cause, '外发基础选项加载失败，请重新加载。');
    } finally {
      if (owned.isCurrent()) loading.value = false;
    }
  }

  /** 读回上次没确认结果的提交；读不出来就停用新建 */
  function restorePending(): boolean {
    try {
      const raw = owned.read();
      session.pendingRaw = raw;
      if (raw === null) return true;
      const value = parsePendingRecord(raw, entry);
      pending.value = value;
      if (!legacyRequest.value) {
        source.value = value.source_kind;
        sendDate.value = value.planned_dispatch_date;
        returnDate.value = value.expected_return_date;
        remark.value = value.remark;
      }
      return true;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return false;
      storageError.value = true;
      error.value = '本地待核对请求记录无法读取，已暂停新建。请先确认之前的提交结果。';
      return false;
    }
  }

  function back() {
    router.push({ name: 'workshop-outsourcing' });
  }

  onMounted(async () => {
    if (!state.storageAvailable() || !restorePending()) return;
    // 已停用的独立外发单只按原编号查询，不把原单的数量、加工厂和库区带入总单。
    if (!legacyRequest.value) await initialize();
    if (!owned.isCurrent() || !pending.value) return;
    await order.whileSaving(() => order.recoverPending(false));
  });
  onBeforeUnmount(() => {
    session.disposed = true;
    session.sourceRequest += 1;
  });

  return {
    ...state,
    ...catalog,
    ...lines,
    ...pieces,
    ...focus,
    ...terms,
    ...powder,
    ...table,
    ...totals,
    ...sources,
    ...selection,
    ...validation,
    ...order,
    saving,
    initialize,
    back
  };
}

export type TubeOrderForm = ReturnType<typeof useTubeOrderForm>;
